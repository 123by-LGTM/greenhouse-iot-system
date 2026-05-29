#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
数据库初始化脚本 - 运行一次即可
"""

import pymysql

# 数据库配置（使用 root 或 shared 用户都可以）
DB_CONFIG = {
    'host': 'localhost',
    'user': 'shared',
    'password': '123456',
    'database': 'greenhouse_data',
    'charset': 'utf8mb4'
}

def init_database():
    print("=" * 50)
    print("初始化温室监测数据库表")
    print("=" * 50)
    
    try:
        conn = pymysql.connect(**DB_CONFIG)
        cursor = conn.cursor()
        
        # 创建数据表
        create_table_sql = """
        CREATE TABLE IF NOT EXISTS telemetry (
            id BIGINT AUTO_INCREMENT PRIMARY KEY,
            device_key VARCHAR(50) NOT NULL COMMENT '传感器名称',
            value VARCHAR(20) NOT NULL COMMENT '传感器数值',
            timestamp BIGINT NOT NULL COMMENT 'Unix时间戳(毫秒)',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
        """
        cursor.execute(create_table_sql)
        print("✅ 数据表 'telemetry' 已创建")
        
        # 创建索引（加速查询）
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_device_time 
            ON telemetry (device_key, timestamp)
        """)
        print("✅ 索引已创建")
        
        conn.commit()
        cursor.close()
        conn.close()
        
        print("\n🎉 数据库表初始化完成！")
        
    except pymysql.Error as e:
        print(f"❌ 数据库错误: {e}")

if __name__ == "__main__":
    init_database()