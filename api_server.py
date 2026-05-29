#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Flask API 服务 - 供手机App查询MySQL历史数据
运行在树莓派上，手机通过树莓派IP访问
"""

from flask import Flask, jsonify, request
from db_manager import get_history
import os
from datetime import datetime

app = Flask(__name__)


# ✅ 新增：定义根路径
@app.route('/', methods=['GET'])
def root():
    """根路径返回服务信息"""
    return jsonify({
        'service': 'greenhouse-api',
        'status': 'running',
        'version': '1.0',
        'endpoints': {
            'health': '/api/health',
            'history': '/api/history/<sensor_key>?days=<days>',
            'sensors': '/api/sensors'
        },
        'example': 'http://192.168.28.140:5000/api/history/temperature?days=7'
    })


@app.route('/api/history/<key>', methods=['GET'])
def get_history_api(key):
    """查询历史数据
    用法: GET http://树莓派IP:5000/api/history/temperature?days=7
    """
    days = request.args.get('days', 7, type=int)
    
    # 限制最大查询天数
    if days > 365:
        days = 365
    
    data = get_history(key, days)
    
    return jsonify({
        'device_key': key,
        'days': days,
        'data_count': len(data),
        'data': data
    })


@app.route('/api/health', methods=['GET'])
def health_check():
    """健康检查"""
    return jsonify({
        'status': 'ok',
        'service': 'greenhouse-api',
        'timestamp': datetime.now().isoformat()
    })


@app.route('/api/sensors', methods=['GET'])
def get_sensors():
    """获取所有传感器列表"""
    return jsonify({
        'sensors': ['temperature', 'light', 'soil', 'rain', 'fire', 'pump', 'auto_mode', 'temp_threshold']
    })


if __name__ == '__main__':
    # 获取树莓派IP地址（只取第一个）
    ip_list = os.popen('hostname -I').read().strip().split()
    main_ip = ip_list[0] if ip_list else '127.0.0.1'
    
    print("=" * 50)
    print("🌱 温室环境 API 服务")
    print("=" * 50)
    print(f"✅ 服务已启动")
    print(f"📡 树莓派 IP: {main_ip}")
    print(f"🔗 测试地址: http://{main_ip}:5000/")
    print(f"📊 健康检查: http://{main_ip}:5000/api/health")
    print(f"📈 查询示例: http://{main_ip}:5000/api/history/temperature?days=7")
    print("=" * 50)
    print("按 Ctrl+C 停止服务")
    print("=" * 50)
    
    app.run(host='0.0.0.0', port=5000, debug=False)