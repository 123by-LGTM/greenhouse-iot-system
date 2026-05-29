#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
数据库操作模块 - 供主程序调用
"""

import pymysql
import time
from datetime import datetime

# ==================== 数据库配置 ====================
DB_CONFIG = {
    'host': 'localhost',
    'user': 'shared',              # 用 shared 用户
    'password': '123456',          # 你的密码
    'database': 'greenhouse_data',
    'charset': 'utf8mb4',
    'autocommit': True
}

# 传感器列表
SENSOR_KEYS = ['temperature', 'light', 'soil', 'rain', 'fire', 'pump', 'auto_mode', 'temp_threshold']


def get_connection():
    """获取数据库连接"""
    try:
        return pymysql.connect(**DB_CONFIG)
    except pymysql.Error as e:
        print(f"❌ 数据库连接失败: {e}")
        return None


def save_telemetry_batch(data: dict):
    """批量保存所有传感器数据"""
    conn = get_connection()
    if not conn:
        return False
    
    timestamp = int(time.time() * 1000)  # 毫秒时间戳
    
    try:
        cursor = conn.cursor()
        sql = "INSERT INTO telemetry (device_key, value, timestamp) VALUES (%s, %s, %s)"
        
        rows = []
        for key in SENSOR_KEYS:
            if key in data:
                rows.append((key, str(data[key]), timestamp))
        
        if rows:
            cursor.executemany(sql, rows)
            conn.commit()
            print(f"💾 已保存 {len(rows)} 条数据到 MySQL")
        
        cursor.close()
        conn.close()
        return True
        
    except pymysql.Error as e:
        print(f"❌ 保存失败: {e}")
        return False


def save_single_sensor(key: str, value, timestamp: int = None):
    """保存单个传感器数据"""
    conn = get_connection()
    if not conn:
        return False
    
    if timestamp is None:
        timestamp = int(time.time() * 1000)
    
    try:
        cursor = conn.cursor()
        sql = "INSERT INTO telemetry (device_key, value, timestamp) VALUES (%s, %s, %s)"
        cursor.execute(sql, (key, str(value), timestamp))
        conn.commit()
        cursor.close()
        conn.close()
        return True
    except pymysql.Error as e:
        print(f"❌ 保存 {key} 失败: {e}")
        return False


def get_history(key: str, days: int):
    """查询指定传感器在最近N天内的历史数据"""
    conn = get_connection()
    if not conn:
        return []
    
    cutoff_time = int((datetime.now().timestamp() - days * 86400) * 1000)
    
    try:
        cursor = conn.cursor()
        sql = """
            SELECT value, timestamp 
            FROM telemetry 
            WHERE device_key = %s AND timestamp >= %s 
            ORDER BY timestamp ASC
        """
        cursor.execute(sql, (key, cutoff_time))
        results = [{'value': row[0], 'ts': row[1]} for row in cursor.fetchall()]
        cursor.close()
        conn.close()
        print(f"📊 查询 {key} 最近{days}天: {len(results)} 条")
        return results
        
    except pymysql.Error as e:
        print(f"❌ 查询失败: {e}")
        return []


def get_stats():
    """获取数据库统计信息"""
    conn = get_connection()
    if not conn:
        return {}
    
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT device_key, COUNT(*) as count, MIN(timestamp) as oldest, MAX(timestamp) as newest
            FROM telemetry 
            GROUP BY device_key
        """)
        results = {}
        for row in cursor.fetchall():
            results[row[0]] = {
                'count': row[1],
                'oldest': datetime.fromtimestamp(row[2]/1000).strftime('%Y-%m-%d %H:%M:%S'),
                'newest': datetime.fromtimestamp(row[3]/1000).strftime('%Y-%m-%d %H:%M:%S')
            }
        cursor.close()
        conn.close()
        return results
    except pymysql.Error as e:
        print(f"❌ 获取统计失败: {e}")
        return {}


def clean_old_data(days: int = 30):
    """清理超过指定天数的旧数据"""
    conn = get_connection()
    if not conn:
        return 0
    
    cutoff_time = int((datetime.now().timestamp() - days * 86400) * 1000)
    
    try:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM telemetry WHERE timestamp < %s", (cutoff_time,))
        deleted = cursor.rowcount
        conn.commit()
        cursor.close()
        conn.close()
        if deleted > 0:
            print(f"🗑️ 清理了 {deleted} 条超过 {days} 天的旧数据")
        return deleted
    except pymysql.Error as e:
        print(f"❌ 清理失败: {e}")
        return 0