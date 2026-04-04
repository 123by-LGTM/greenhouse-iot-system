import RPi.GPIO as GPIO
import time
import os
import smbus2
from RPLCD.i2c import CharLCD

# ===================== 引脚定义（严格对应整合接线图）=====================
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

# ===================== 阈值配置（可根据温室环境调整）=====================
TEMP_THRESHOLD = 30.0    # 温度>30℃自动灌溉
LIGHT_AO_THRESHOLD = 200 # 光敏AO>200（干燥）自动灌溉
RAIN_AO_THRESHOLD = 100  # 雨滴AO<100（下雨）停止灌溉
FIRE_AO_THRESHOLD = 80   # 火焰AO<80（有火）报警

# ===================== PCF8591 AD/DA驱动 =====================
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

# ===================== DS18B20 温度读取 =====================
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

# ===================== 系统初始化 =====================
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
    # 兼容0x27/0x3F两种LCD地址
    try:
        lcd = CharLCD(i2c_expander='PCF8574', address=0x27, port=1, cols=16, rows=2)
    except:
        lcd = CharLCD(i2c_expander='PCF8574', address=0x3F, port=1, cols=16, rows=2)

    # 开机欢迎
    lcd.clear()
    lcd.write_string("GreenHouse Init")
    time.sleep(2)
    return adc, lcd

# ===================== 工具函数 =====================
def beep(times=1, interval=0.2):
    for _ in range(times):
        GPIO.output(BUZZER, GPIO.HIGH)
        time.sleep(interval)
        GPIO.output(BUZZER, GPIO.LOW)
        time.sleep(interval)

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

def water_on():
    GPIO.output(RELAY, GPIO.HIGH)  # 高电平触发继电器吸合

def water_off():
    GPIO.output(RELAY, GPIO.LOW)   # 低电平断开

# ===================== 主逻辑 =====================
if __name__ == "__main__":
    adc, lcd = init_system()
    try:
        print("=== 温室环境监测系统已启动 ===")
        while True:
            # 1. 读取所有传感器数据
            temp = read_ds18b20()
            light_ao = adc.read(0)
            rain_ao = adc.read(1)
            fire_ao = adc.read(2)
            
            # DO口状态（低电平触发）
            is_fire = GPIO.input(FIRE_DO) == GPIO.LOW
            is_rain = GPIO.input(RAIN_DO) == GPIO.LOW
            is_dry = light_ao > LIGHT_AO_THRESHOLD
            manual = GPIO.input(KEY) == GPIO.LOW

            # 2. LCD显示
            lcd.clear()
            lcd.write_string(f"T:{temp:.1f}C L:{light_ao:3d}")
            lcd.crlf()
            lcd.write_string(f"F:{fire_ao:3d} R:{rain_ao:3d}")

            # ===================== 控制台打印 =====================
            print(f"温度: {temp:.1f}°C | 光照: {light_ao} | 火焰: {fire_ao} | 雨滴: {rain_ao}")
            print(f"状态 → 火灾:{is_fire} | 下雨:{is_rain} | 干燥:{is_dry} | 手动:{manual}")

            # 3. 优先级控制逻辑
            if is_fire:
                print("⚠️  检测到火灾！报警 + 关闭水泵")
                led_red()
                beep(times=5)
                water_off()
            elif is_rain:
                print("🌧️  正在下雨，关闭水泵")
                led_yellow()
                water_off()
            elif temp > TEMP_THRESHOLD or is_dry or manual:
                print("💧 启动灌溉水泵")
                led_yellow()
                water_on()
                if manual:
                    beep(times=1)
            else:
                print("✅ 环境正常，无需灌溉")
                led_green()
                water_off()

            print("-" * 60)
            time.sleep(1)

    except KeyboardInterrupt:
        # 安全退出
        water_off()
        lcd.clear()
        lcd.write_string("System Stopped")
        GPIO.cleanup()
        print("\n=== 系统已安全退出 ===")
    except Exception as e:
        print(f"系统错误: {e}")
        water_off()
        GPIO.cleanup()