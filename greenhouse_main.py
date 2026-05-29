#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import time
import json
import os
import smbus2
import paho.mqtt.client as mqtt
import RPi.GPIO as GPIO
from RPLCD.i2c import CharLCD
from db_manager import save_telemetry_batch

# ==================== 硬件配置 ====================
LED_R = 17
LED_G = 27
LED_B = 22
RELAY = 18
KEY = 24

LIGHT_DO = 5
FIRE_DO = 6
RAIN_DO = 13
SOIL_DO = 20

PCF8591_ADDR = 0x48

# ==================== 阈值配置 ====================
TEMP_THRESHOLD = 30.0
LIGHT_AO_THRESHOLD = 200
RAIN_AO_THRESHOLD = 100
SOIL_AO_THRESHOLD = 254   # 修改：190 -> 254

# ==================== ThingsBoard 配置 ====================
THINGSBOARD_HOST = "192.168.28.140"
THINGSBOARD_PORT = 1883
ACCESS_TOKEN = "ea5InHAvM1FEC7GOKlOG"

# ==================== 全局变量 ====================
cloud_temp_threshold = TEMP_THRESHOLD
auto_mode = True
manual_pump = 0

# ==================== PCF8591 ====================
class PCF8591:
    def __init__(self, addr=PCF8591_ADDR):
        self.bus = smbus2.SMBus(1)
        self.addr = addr
    def read(self, chn):
        if 0 <= chn <= 3:
            self.bus.write_byte(self.addr, 0x40 | chn)
            self.bus.read_byte(self.addr)
            return self.bus.read_byte(self.addr)
        return -1

# ==================== DS18B20 ====================
def read_ds18b20():
    try:
        os.system("modprobe w1-gpio > /dev/null 2>&1")
        os.system("modprobe w1-therm > /dev/null 2>&1")
        device = [f for f in os.listdir("/sys/bus/w1/devices/") if f.startswith("28-")][0]
        with open(f"/sys/bus/w1/devices/{device}/w1_slave", "r") as f:
            lines = f.readlines()
        if lines[0].strip()[-3:] == "YES":
            return float(lines[1].split("t=")[1]) / 1000.0
        return 0.0
    except:
        return 0.0

# ==================== 硬件控制 ====================
def led_green():
    GPIO.output(LED_R, GPIO.LOW)
    GPIO.output(LED_G, GPIO.HIGH)
    GPIO.output(LED_B, GPIO.LOW)

def led_yellow():
    GPIO.output(LED_R, GPIO.HIGH)
    GPIO.output(LED_G, GPIO.HIGH)
    GPIO.output(LED_B, GPIO.LOW)

def led_red():
    GPIO.output(LED_R, GPIO.HIGH)
    GPIO.output(LED_G, GPIO.LOW)
    GPIO.output(LED_B, GPIO.LOW)

def led_off():
    GPIO.output(LED_R, GPIO.LOW)
    GPIO.output(LED_G, GPIO.LOW)
    GPIO.output(LED_B, GPIO.LOW)

def water_on():
    GPIO.output(RELAY, GPIO.HIGH)
    print("💧 水泵已开启")

def water_off():
    GPIO.output(RELAY, GPIO.LOW)
    print("💧 水泵已关闭")

# ==================== 自动控制逻辑 ====================
def auto_control(temp, light_ao, rain_ao, fire_ao, soil_ao, is_fire, is_rain, is_dry, is_soil_dry, manual):
    global auto_mode, manual_pump, cloud_temp_threshold
    
    if not auto_mode:
        if manual_pump == 1:
            print("💧 手动模式：远程命令打开水泵")
            water_on()
        else:
            water_off()
        return
    
    if is_fire:
        print("⚠️ 火灾 → 打开水泵")
        led_red()
        water_on()
    elif is_rain:
        print("🌧️ 下雨 → 关闭水泵")
        led_yellow()
        water_off()
    elif temp > cloud_temp_threshold:
        print(f"🌡️ 温度({temp:.1f}°C) > 阈值({cloud_temp_threshold}°C) → 打开水泵")
        led_yellow()
        water_on()
    # 已去掉光照自动开泵功能（原 elif is_dry 分支被注释）
    # elif is_dry:
    #     print(f"☀️ 光照太干 ({light_ao} > {LIGHT_AO_THRESHOLD}) → 打开水泵")
    #     led_yellow()
    #     water_on()
    elif is_soil_dry:
        print(f"🌱 土壤太干 ({soil_ao} > {SOIL_AO_THRESHOLD}) → 打开水泵")
        led_yellow()
        water_on()
    elif manual:
        print("🔘 本地按键按下 → 打开水泵")
        led_yellow()
        water_on()
    else:
        print("✅ 环境正常 → 关闭水泵")
        led_green()
        water_off()

# ==================== MQTT 回调 ====================
def on_connect(client, userdata, flags, rc):
    if rc == 0:
        print("✅ MQTT连接ThingsBoard成功！")
        client.subscribe("v1/devices/me/rpc/request/+")
    else:
        print(f"❌ MQTT连接失败，返回码：{rc}")

def on_message(client, userdata, msg):
    global cloud_temp_threshold, auto_mode, manual_pump
    
    topic = msg.topic
    try:
        payload = json.loads(msg.payload.decode())
    except:
        print(f"无法解析指令: {msg.payload}")
        return
    
    print(f"📨 收到指令: {topic} -> {payload}")
    
    if "rpc/request" in topic:
        request_id = topic.split("/")[-1]
        method = payload.get("method")
        params = payload.get("params", {})
        
        if method == "setTempThreshold":
            cloud_temp_threshold = params.get("value", cloud_temp_threshold)
            print(f"🌡️ 温度阈值已更新为: {cloud_temp_threshold}℃")
            client.publish(f"v1/devices/me/rpc/response/{request_id}", json.dumps({"success": True}))
            
        elif method == "setAutoMode":
            auto_mode = params.get("value", True)
            print(f"🔄 自动模式: {auto_mode}")
            # 新增：立即上报 auto_mode 状态
            client.publish("v1/devices/me/telemetry", json.dumps({"auto_mode": auto_mode}))
            print(f"📤 已主动上报自动模式状态: {auto_mode}")
            client.publish(f"v1/devices/me/rpc/response/{request_id}", json.dumps({"success": True}))
            
        elif method == "setManualPump":
            manual_pump = params.get("value", 0)
            print(f"💧 手动水泵控制: {manual_pump}")
            # 立即执行水泵动作
            if manual_pump == 1:
                water_on()
            else:
                water_off()
            # 立即上报水泵状态
            actual_pump = GPIO.input(RELAY)
            client.publish("v1/devices/me/telemetry", json.dumps({"pump": actual_pump}))
            print(f"📤 已主动上报水泵状态: {actual_pump}")
            client.publish(f"v1/devices/me/rpc/response/{request_id}", json.dumps({"success": True}))
            
        elif method == "getStatus":
            status = {
                "temperature": read_ds18b20(),
                "temp_threshold": cloud_temp_threshold,
                "auto_mode": auto_mode,
                "pump_status": GPIO.input(RELAY)
            }
            client.publish(f"v1/devices/me/rpc/response/{request_id}", json.dumps(status))
        else:
            print(f"❓ 未知方法: {method}")

# ==================== 初始化 ====================
def init_system():
    GPIO.setmode(GPIO.BCM)
    GPIO.setwarnings(False)

    GPIO.setup(LED_R, GPIO.OUT, initial=GPIO.LOW)
    GPIO.setup(LED_G, GPIO.OUT, initial=GPIO.LOW)
    GPIO.setup(LED_B, GPIO.OUT, initial=GPIO.LOW)
    GPIO.setup(RELAY, GPIO.OUT, initial=GPIO.LOW)
    GPIO.setup(KEY, GPIO.IN, pull_up_down=GPIO.PUD_UP)
    GPIO.setup(LIGHT_DO, GPIO.IN)
    GPIO.setup(FIRE_DO, GPIO.IN)
    GPIO.setup(RAIN_DO, GPIO.IN)
    GPIO.setup(SOIL_DO, GPIO.IN)

    adc = PCF8591()

    try:
        lcd = CharLCD(
            i2c_expander='PCF8574',
            address=0x27,
            port=1,
            cols=16,
            rows=2,
            dotsize=8,
            charmap='A02',
            auto_linebreaks=False,
            backlight_enabled=True
        )
    except:
        lcd = CharLCD(
            i2c_expander='PCF8574',
            address=0x3F,
            port=1,
            cols=16,
            rows=2,
            dotsize=8,
            charmap='A02',
            auto_linebreaks=False,
            backlight_enabled=True
        )

    lcd.clear()
    lcd.write_string("GreenHouse Init")
    time.sleep(2)
    return adc, lcd

# ==================== 数据上传（整合MySQL） ====================
def upload_telemetry(client, adc, lcd):
    temp = read_ds18b20()
    light_ao = adc.read(0)
    rain_ao = adc.read(1)
    fire_ao = adc.read(2)
    soil_ao = adc.read(3)
    
    is_fire = GPIO.input(FIRE_DO) == GPIO.LOW
    is_rain = GPIO.input(RAIN_DO) == GPIO.LOW
    is_dry = light_ao > LIGHT_AO_THRESHOLD
    is_soil_dry = soil_ao > SOIL_AO_THRESHOLD
    manual = GPIO.input(KEY) == GPIO.LOW
    pump_status = GPIO.input(RELAY)
    
    auto_control(temp, light_ao, rain_ao, fire_ao, soil_ao, is_fire, is_rain, is_dry, is_soil_dry, manual)
    
    lcd.clear()
    lcd.write_string(f"T:{temp:.1f} L:{light_ao:3d}")
    lcd.crlf()
    lcd.write_string(f"S:{soil_ao:3d}F:{fire_ao:3d}R:{rain_ao:3d}")
    
    print(f"温度:{temp:.1f}°C 光照:{light_ao} 土壤:{soil_ao} 火焰:{fire_ao} 雨滴:{rain_ao}")
    print(f"火灾:{is_fire} 下雨:{is_rain} 光干:{is_dry} 土干:{is_soil_dry} 手动:{manual}")
    
    # 实时打印 fire_alarm 值（数字信号）
    fire_alarm_value = 1 if is_fire else 0
    print(f"🔥 fire_alarm实时值: {fire_alarm_value} (1=有火,0=无火)")
    
    telemetry_data = {
        "temperature": round(temp, 1),
        "light": round(light_ao, 0),
        "soil": round(soil_ao, 0),
        "rain": round(rain_ao, 0),
        "fire": round(fire_ao, 0),
        "fire_alarm": fire_alarm_value,
        "pump": pump_status,
        "auto_mode": auto_mode,
        "temp_threshold": cloud_temp_threshold,
        "is_raining": 1 if is_rain else 0
    }
    
    # 1. 上传到 ThingsBoard
    client.publish("v1/devices/me/telemetry", json.dumps(telemetry_data))
    print(f"📤 数据上传 ThingsBoard 成功")
    
    # 2. 保存到 MySQL
    save_telemetry_batch(telemetry_data)
    
    print("-" * 60)

# ==================== 主程序 ====================
def main():
    adc, lcd = init_system()
    
    client = mqtt.Client()
    client.username_pw_set(ACCESS_TOKEN)
    client.on_connect = on_connect
    client.on_message = on_message
    
    try:
        client.connect(THINGSBOARD_HOST, THINGSBOARD_PORT, 60)
    except Exception as e:
        print(f"MQTT连接失败: {e}")
        return
    
    client.loop_start()
    
    print("🚀 温室环境监测系统已启动")
    print("   ├── ThingsBoard 云端监控（实时）")
    print("   └── MySQL 本地存储（归档）")
    
    try:
        while True:
            upload_telemetry(client, adc, lcd)
            time.sleep(3)
    except KeyboardInterrupt:
        print("\n=== 系统正在退出 ===")
        water_off()
        lcd.clear()
        lcd.write_string("System Stopped")
        client.loop_stop()
        client.disconnect()
        GPIO.cleanup()
        print("=== 系统已安全退出 ===")
    except Exception as e:
        print(f"系统错误: {e}")
        water_off()
        GPIO.cleanup()

if __name__ == "__main__":
    main()