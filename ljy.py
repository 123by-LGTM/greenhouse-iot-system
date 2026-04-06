#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import time
import json
import threading
import os
import smbus2
import paho.mqtt.client as mqtt
import RPi.GPIO as GPIO
from RPLCD.i2c import CharLCD

# ==================== 硬件配置（从 testfirst.py 移植）====================
# 三色LED
LED_R = 17
LED_G = 27
LED_B = 22

# 继电器（水泵，高电平触发）
RELAY = 18

# 有源蜂鸣器
BUZZER = 23

# 轻触开关
KEY = 24

# 传感器DO口（数字输出）
LIGHT_DO = 5    # 光敏DO
FIRE_DO = 6     # 火焰DO
RAIN_DO = 13    # 雨滴DO

# PCF8591 I2C地址
PCF8591_ADDR = 0x48

# ==================== 阈值配置（可根据温室环境调整）====================
TEMP_THRESHOLD = 30.0    # 温度>30℃自动灌溉
LIGHT_AO_THRESHOLD = 200 # 光敏AO>200（干燥）自动灌溉
RAIN_AO_THRESHOLD = 100  # 雨滴AO<100（下雨）停止灌溉
FIRE_AO_THRESHOLD = 80   # 火焰AO<80（有火）报警

# ==================== ThingsBoard 配置 ====================
THINGSBOARD_HOST = "192.168.28.140"
THINGSBOARD_PORT = 1883
ACCESS_TOKEN = "ea5InHAvM1FEC7GOKlOG"  # 你的设备 Token

# ==================== 全局变量（存储云端下发的设置）====================
# 温度阈值（可从云端修改）
cloud_temp_threshold = TEMP_THRESHOLD
# 自动模式（True=自动，False=手动）
auto_mode = True
# 手动控制水泵（0=关，1=开）
manual_pump = 0

# ==================== PCF8591 AD/DA驱动 ====================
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

# ==================== DS18B20 温度读取 ====================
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

# ==================== 硬件控制函数 ====================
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

def beep(times=1, interval=0.2):
    for _ in range(times):
        GPIO.output(BUZZER, GPIO.HIGH)
        time.sleep(interval)
        GPIO.output(BUZZER, GPIO.LOW)
        time.sleep(interval)

def water_on():
    GPIO.output(RELAY, GPIO.HIGH)
    print("💧 水泵已开启")

def water_off():
    GPIO.output(RELAY, GPIO.LOW)
    print("💧 水泵已关闭")

# ==================== 自动控制逻辑 ====================
def auto_control(temp, light_ao, rain_ao, fire_ao, is_fire, is_rain, is_dry, manual):
    global auto_mode, manual_pump, cloud_temp_threshold
    
    # 手动模式
    if not auto_mode:
        if manual_pump == 1:
            water_on()
        else:
            water_off()
        return
    
    # 自动模式（优先级：火灾 > 下雨 > 高温/干燥 > 正常）
    if is_fire:
        print("⚠️ 检测到火灾！报警 + 关闭水泵")
        led_red()
        beep(times=5)
        water_off()
    elif is_rain:
        print("🌧️ 正在下雨，关闭水泵")
        led_yellow()
        water_off()
    elif temp > cloud_temp_threshold or is_dry or manual:
        print("💧 启动灌溉水泵")
        led_yellow()
        water_on()
        if manual:
            beep(times=1)
    else:
        print("✅ 环境正常，无需灌溉")
        led_green()
        water_off()

# ==================== MQTT 回调函数（接收云端指令）====================
def on_connect(client, userdata, flags, rc):
    if rc == 0:
        print("✅ MQTT连接ThingsBoard成功！")
        # 订阅 RPC 请求主题（接收云端指令）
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
    
    # 解析 RPC 请求
    if "rpc/request" in topic:
        request_id = topic.split("/")[-1]
        
        method = payload.get("method")
        params = payload.get("params", {})
        
        if method == "setTempThreshold":
            # 设置温度阈值
            cloud_temp_threshold = params.get("value", cloud_temp_threshold)
            print(f"🌡️ 温度阈值已更新为: {cloud_temp_threshold}℃")
            client.publish(f"v1/devices/me/rpc/response/{request_id}", json.dumps({"success": True}))
            
        elif method == "setAutoMode":
            # 设置自动/手动模式
            auto_mode = params.get("value", True)
            print(f"🔄 自动模式: {auto_mode}")
            client.publish(f"v1/devices/me/rpc/response/{request_id}", json.dumps({"success": True}))
            
        elif method == "setManualPump":
            # 手动控制水泵
            manual_pump = params.get("value", 0)
            print(f"💧 手动水泵控制: {manual_pump}")
            client.publish(f"v1/devices/me/rpc/response/{request_id}", json.dumps({"success": True}))
            
        elif method == "getStatus":
            # 获取当前状态
            status = {
                "temperature": read_ds18b20(),
                "temp_threshold": cloud_temp_threshold,
                "auto_mode": auto_mode,
                "pump_status": GPIO.input(RELAY)
            }
            client.publish(f"v1/devices/me/rpc/response/{request_id}", json.dumps(status))
        
        else:
            print(f"❓ 未知方法: {method}")

# ==================== 系统初始化 ====================
def init_system():
    GPIO.setmode(GPIO.BCM)
    GPIO.setwarnings(False)

    # LED初始化
    GPIO.setup(LED_R, GPIO.OUT, initial=GPIO.LOW)
    GPIO.setup(LED_G, GPIO.OUT, initial=GPIO.LOW)
    GPIO.setup(LED_B, GPIO.OUT, initial=GPIO.LOW)

    # 继电器初始化（高电平吸合，默认断开）
    GPIO.setup(RELAY, GPIO.OUT, initial=GPIO.LOW)

    # 蜂鸣器初始化
    GPIO.setup(BUZZER, GPIO.OUT, initial=GPIO.LOW)

    # 按键初始化（上拉输入，按下为低电平）
    GPIO.setup(KEY, GPIO.IN, pull_up_down=GPIO.PUD_UP)

    # 传感器DO口初始化
    GPIO.setup(LIGHT_DO, GPIO.IN)
    GPIO.setup(FIRE_DO, GPIO.IN)
    GPIO.setup(RAIN_DO, GPIO.IN)

    # 初始化PCF8591和LCD
    adc = PCF8591()
    try:
        lcd = CharLCD(i2c_expander='PCF8574', address=0x27, port=1, cols=16, rows=2)
    except:
        lcd = CharLCD(i2c_expander='PCF8574', address=0x3F, port=1, cols=16, rows=2)

    lcd.clear()
    lcd.write_string("GreenHouse Init")
    time.sleep(2)
    return adc, lcd

# ==================== 数据上传函数 ====================
def upload_telemetry(client, adc, lcd):
    """采集并上传传感器数据"""
    # 读取所有传感器数据
    temp = read_ds18b20()
    light_ao = adc.read(0)
    rain_ao = adc.read(1)
    fire_ao = adc.read(2)
    
    # DO口状态（低电平触发）
    is_fire = GPIO.input(FIRE_DO) == GPIO.LOW
    is_rain = GPIO.input(RAIN_DO) == GPIO.LOW
    is_dry = light_ao > LIGHT_AO_THRESHOLD
    manual = GPIO.input(KEY) == GPIO.LOW
    pump_status = GPIO.input(RELAY)
    
    # 执行本地自动控制
    auto_control(temp, light_ao, rain_ao, fire_ao, is_fire, is_rain, is_dry, manual)
    
    # LCD显示
    lcd.clear()
    lcd.write_string(f"T:{temp:.1f}C L:{light_ao:3d}")
    lcd.crlf()
    lcd.write_string(f"F:{fire_ao:3d} R:{rain_ao:3d}")
    
    # 控制台打印
    print(f"温度: {temp:.1f}°C | 光照: {light_ao} | 火焰: {fire_ao} | 雨滴: {rain_ao}")
    print(f"状态 → 火灾:{is_fire} | 下雨:{is_rain} | 干燥:{is_dry} | 手动:{manual}")
    
    # 组装上传数据
    telemetry_data = {
        "temperature": round(temp, 1),
        "light": round(light_ao, 0),
        "rain": round(rain_ao, 0),
        "fire": round(fire_ao, 0),
        "pump": pump_status,
        "auto_mode": auto_mode,
        "temp_threshold": cloud_temp_threshold
    }
    
    # 上传到 ThingsBoard
    client.publish("v1/devices/me/telemetry", json.dumps(telemetry_data))
    print(f"📤 数据上传成功: {telemetry_data}")
    print("-" * 60)

# ==================== 主程序 ====================
def main():
    # 初始化硬件
    adc, lcd = init_system()
    
    # 创建 MQTT 客户端
    client = mqtt.Client()
    client.username_pw_set(ACCESS_TOKEN)
    client.on_connect = on_connect
    client.on_message = on_message
    
    # 连接 ThingsBoard
    try:
        client.connect(THINGSBOARD_HOST, THINGSBOARD_PORT, 60)
    except Exception as e:
        print(f"MQTT连接失败: {e}")
        return
    
    # 启动 MQTT 循环（在后台线程中运行）
    client.loop_start()
    
    print("🚀 温室环境监测系统已启动（支持云端控制）")
    beep(1, 0.1)
    
    try:
        while True:
            # 每 3 秒上传一次数据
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
