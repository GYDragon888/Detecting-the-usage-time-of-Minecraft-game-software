import sys
import time
import json
import os
import glob
import logging
from logging.handlers import RotatingFileHandler
from datetime import datetime, timedelta
from PyQt5.QtWidgets import *
from PyQt5.QtCore import *
from PyQt5.QtGui import *
import psutil
import threading
from collections import defaultdict


class QtLogHandler(logging.Handler):
    """自定义日志处理器，将日志发送到Qt信号"""

    def __init__(self, signal):
        super().__init__()
        self.signal = signal
        self.setLevel(logging.DEBUG)

        # 设置格式
        formatter = logging.Formatter(
            '%(asctime)s | %(levelname)-8s | %(message)s',
            datefmt='%H:%M:%S'
        )
        self.setFormatter(formatter)

    def emit(self, record):
        """发送日志记录到UI"""
        try:
            msg = self.format(record)
            self.signal.emit(msg)
        except Exception:
            self.handleError(record)


class JavaTimeTracker(QMainWindow):
    # 定义信号
    signal_update_status = pyqtSignal()
    signal_update_display = pyqtSignal()
    signal_debug_info = pyqtSignal(str)
    signal_log_message = pyqtSignal(str)  # 日志信号

    def __init__(self):
        super().__init__()

        # 初始化日志计数器
        self.log_count = 0
        self.error_count = 0
        self.warning_count = 0

        # 初始化UI组件引用（防止AttributeError）
        self.log_text = None
        self.log_count_label = None
        self.error_count_label = None
        self.warning_count_label = None
        self.auto_scroll_check = None

        # 连接信号
        self.signal_log_message.connect(self.append_log)

        # 初始化日志系统
        self.init_logging()

        self.running = True
        self.java_processes = {}
        self.process_times = defaultdict(timedelta)
        self.current_date = datetime.now().strftime('%Y-%m-%d')
        self.daily_records = self.load_today_records()
        self.all_records = self.load_all_records()
        self.tray_icon = None
        self.is_minimized_to_tray = False

        # Java运行时间追踪相关变量
        self.java_session_start = None
        self.java_session_active = False
        self.current_session_name = "Java程序"
        self.session_process_names = set()

        # 调试相关
        self.debug_mode = True
        self.filtered_processes = []

        # 白名单和黑名单配置
        self.allowed_java_apps = [
            'minecraft', 'mc', 'idea', 'eclipse', 'netbeans',
            'intellij', 'jar', 'javaw', 'java.exe', 'javaw.exe'
        ]

        self.ignored_processes = [
            'jusched.exe', 'jucheck.exe', 'java-rmi.exe',
            'javaws.exe', 'jp2launcher.exe',
            'armsvc.exe', 'javacpl.exe'
        ]

        # 连接其他信号
        self.signal_update_status.connect(self.update_status)
        self.signal_update_display.connect(self.update_display)
        self.signal_debug_info.connect(self.update_debug_info)

        self.logger.info("Java时间追踪器初始化开始")
        self.initUI()
        self.create_tray_icon()
        self.logger.info("UI初始化完成，开始监控")
        self.start_monitoring()

    def init_logging(self):
        """
        初始化日志系统
        包含：文件日志（带轮转）、控制台日志、UI日志
        """
        # 创建logs目录
        log_dir = 'logs'
        if not os.path.exists(log_dir):
            os.makedirs(log_dir)

        # 创建主日志记录器
        self.logger = logging.getLogger('JavaTimeTracker')
        self.logger.setLevel(logging.DEBUG)

        # 清除已有的处理器（防止重复添加）
        self.logger.handlers.clear()

        # 日志格式
        file_formatter = logging.Formatter(
            '%(asctime)s | %(levelname)-8s | %(funcName)-20s | %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )

        console_formatter = logging.Formatter(
            '%(asctime)s | %(levelname)-8s | %(message)s',
            datefmt='%H:%M:%S'
        )

        # 1. 文件日志处理器（按日期轮转，保留30天）
        daily_log_file = os.path.join(log_dir, 'tracker.log')
        file_handler = RotatingFileHandler(
            daily_log_file,
            maxBytes=10 * 1024 * 1024,  # 10MB
            backupCount=30,
            encoding='utf-8'
        )
        file_handler.setLevel(logging.DEBUG)
        file_handler.setFormatter(file_formatter)
        self.logger.addHandler(file_handler)

        # 2. 详细调试日志文件
        debug_log_file = os.path.join(log_dir, f'debug_{datetime.now().strftime("%Y%m%d")}.log')
        debug_handler = RotatingFileHandler(
            debug_log_file,
            maxBytes=5 * 1024 * 1024,  # 5MB
            backupCount=7,
            encoding='utf-8'
        )
        debug_handler.setLevel(logging.DEBUG)
        debug_handler.setFormatter(file_formatter)
        self.logger.addHandler(debug_handler)

        # 3. 错误日志文件
        error_log_file = os.path.join(log_dir, 'error.log')
        error_handler = RotatingFileHandler(
            error_log_file,
            maxBytes=5 * 1024 * 1024,
            backupCount=10,
            encoding='utf-8'
        )
        error_handler.setLevel(logging.ERROR)
        error_handler.setFormatter(file_formatter)
        self.logger.addHandler(error_handler)

        # 4. 控制台日志处理器
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(logging.INFO)
        console_handler.setFormatter(console_formatter)
        self.logger.addHandler(console_handler)

        # 5. UI日志处理器（将日志发送到UI）
        ui_handler = QtLogHandler(self.signal_log_message)
        ui_handler.setLevel(logging.DEBUG)
        self.logger.addHandler(ui_handler)

        self.logger.info("=" * 60)
        self.logger.info("日志系统初始化完成")
        self.logger.info(f"日志目录: {os.path.abspath(log_dir)}")
        self.logger.info(f"当前日期: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        self.logger.info("=" * 60)

    def initUI(self):
        self.logger.debug("开始初始化UI")
        self.setWindowTitle('Java程序使用时间记录器')
        self.setGeometry(100, 100, 1100, 800)

        self.setWindowIcon(self.create_app_icon())

        self.setStyleSheet("""
            QMainWindow {
                background-color: #f5f6fa;
            }
            QLabel {
                color: #2c3e50;
            }
            QPushButton {
                background-color: #3498db;
                color: white;
                border: none;
                padding: 8px 16px;
                border-radius: 4px;
                font-weight: bold;
                font-size: 12px;
            }
            QPushButton:hover {
                background-color: #2980b9;
            }
            QPushButton#clearBtn {
                background-color: #e74c3c;
            }
            QPushButton#clearBtn:hover {
                background-color: #c0392b;
            }
            QPushButton#refreshBtn {
                background-color: #27ae60;
            }
            QPushButton#refreshBtn:hover {
                background-color: #229954;
            }
            QPushButton#trayBtn {
                background-color: #8e44ad;
            }
            QPushButton#trayBtn:hover {
                background-color: #7d3c98;
            }
            QPushButton#debugBtn {
                background-color: #f39c12;
            }
            QPushButton#debugBtn:hover {
                background-color: #e67e22;
            }
            QPushButton#ignoreBtn {
                background-color: #e74c3c;
            }
            QPushButton#ignoreBtn:hover {
                background-color: #c0392b;
            }
            QPushButton#exportLogBtn {
                background-color: #16a085;
            }
            QPushButton#exportLogBtn:hover {
                background-color: #1abc9c;
            }
            QGroupBox {
                font-weight: bold;
                border: 2px solid #bdc3c7;
                border-radius: 8px;
                margin-top: 10px;
                padding-top: 20px;
                background-color: white;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 5px 0 5px;
                color: #2c3e50;
            }
            QTableWidget {
                background-color: white;
                border: 1px solid #ddd;
                border-radius: 4px;
                gridline-color: #ecf0f1;
                font-size: 11px;
            }
            QTableWidget::item {
                padding: 6px;
            }
            QHeaderView::section {
                background-color: #3498db;
                color: white;
                padding: 8px;
                border: none;
                font-weight: bold;
                font-size: 11px;
            }
            QTextEdit {
                background-color: #2c3e50;
                color: #ecf0f1;
                border: 1px solid #34495e;
                border-radius: 4px;
                font-family: 'Consolas', 'Courier New', monospace;
                font-size: 11px;
            }
            QListWidget {
                background-color: white;
                border: 1px solid #ddd;
                border-radius: 4px;
                font-size: 11px;
            }
        """)

        # 创建中央部件
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        layout = QVBoxLayout(central_widget)
        layout.setSpacing(10)

        # 标题区域
        title_frame = QFrame()
        title_frame.setStyleSheet("""
            QFrame {
                background-color: #2c3e50;
                border-radius: 8px;
                padding: 10px;
            }
        """)
        title_layout = QHBoxLayout(title_frame)

        title_label = QLabel('🖥️ Java程序使用时间监控器')
        title_label.setStyleSheet("color: white; font-size: 18px; font-weight: bold;")
        title_layout.addWidget(title_label)

        tip_label = QLabel('⏱️ 严格过滤 | 📋 实时日志')
        tip_label.setStyleSheet("color: #f39c12; font-size: 12px;")
        title_layout.addWidget(tip_label)

        layout.addWidget(title_frame)

        # 创建分页布局
        tab_widget = QTabWidget()

        # ============ 主监控页面 ============
        main_tab = QWidget()
        main_layout = QVBoxLayout(main_tab)

        # 当前运行状态
        status_group = QGroupBox('📊 实时监控状态')
        status_layout = QVBoxLayout()

        status_info_layout = QHBoxLayout()

        self.status_indicator = QLabel('●')
        self.status_indicator.setStyleSheet("color: #27ae60; font-size: 16px;")
        status_info_layout.addWidget(self.status_indicator)

        self.status_label = QLabel('监控运行中')
        self.status_label.setStyleSheet("color: #27ae60; font-weight: bold; font-size: 13px;")
        status_info_layout.addWidget(self.status_label)

        status_info_layout.addStretch()

        self.process_count_label = QLabel('Java进程: 0 | 已过滤: 0')
        self.process_count_label.setStyleSheet("font-weight: bold; font-size: 13px;")
        status_info_layout.addWidget(self.process_count_label)

        status_layout.addLayout(status_info_layout)

        # 会话状态
        session_layout = QHBoxLayout()
        self.session_status_label = QLabel('Java会话: 未运行')
        self.session_status_label.setStyleSheet("color: #7f8c8d; font-weight: bold; font-size: 12px;")
        session_layout.addWidget(self.session_status_label)

        self.session_duration_label = QLabel('')
        self.session_duration_label.setStyleSheet("color: #e74c3c; font-weight: bold; font-size: 12px;")
        session_layout.addWidget(self.session_duration_label)
        session_layout.addStretch()

        status_layout.addLayout(session_layout)

        self.running_processes_label = QLabel('暂无运行中的Java程序')
        self.running_processes_label.setStyleSheet("color: #7f8c8d; font-size: 11px; margin: 5px;")
        status_layout.addWidget(self.running_processes_label)

        status_group.setLayout(status_layout)
        main_layout.addWidget(status_group)

        # 今日记录表格
        today_group = QGroupBox('📝 今日使用记录')
        today_layout = QVBoxLayout()

        self.today_table = QTableWidget()
        self.today_table.setColumnCount(5)
        self.today_table.setHorizontalHeaderLabels(['会话名称', '开始时间', '结束时间', '使用时长', '进程数量'])
        self.today_table.horizontalHeader().setStretchLastSection(True)
        self.today_table.setColumnWidth(0, 200)
        self.today_table.setColumnWidth(1, 100)
        self.today_table.setColumnWidth(2, 100)
        self.today_table.setColumnWidth(3, 120)
        self.today_table.setColumnWidth(4, 80)
        self.today_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.today_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.today_table.setAlternatingRowColors(True)
        today_layout.addWidget(self.today_table)

        # 统计信息
        stats_container = QWidget()
        stats_container_layout = QVBoxLayout(stats_container)

        today_stats_layout = QHBoxLayout()
        self.today_time_label = QLabel('今日使用时长: 0小时 0分钟')
        self.today_time_label.setStyleSheet("""
            font-size: 15px; 
            font-weight: bold; 
            color: #e74c3c; 
            padding: 8px;
            background-color: #fdf2f2;
            border-radius: 5px;
        """)
        today_stats_layout.addWidget(self.today_time_label)

        self.today_session_count_label = QLabel('今日会话次数: 0')
        self.today_session_count_label.setStyleSheet("font-size: 13px; color: #7f8c8d; padding: 5px;")
        today_stats_layout.addWidget(self.today_session_count_label)
        today_stats_layout.addStretch()

        stats_container_layout.addLayout(today_stats_layout)

        total_stats_layout = QHBoxLayout()
        self.total_time_label = QLabel('历史总使用时长: 0小时 0分钟')
        self.total_time_label.setStyleSheet("""
            font-size: 15px; 
            font-weight: bold; 
            color: #8e44ad; 
            padding: 8px;
            background-color: #f4ecf7;
            border-radius: 5px;
        """)
        total_stats_layout.addWidget(self.total_time_label)

        self.total_days_label = QLabel('统计天数: 0')
        self.total_days_label.setStyleSheet("font-size: 13px; color: #7f8c8d; padding: 5px;")
        total_stats_layout.addWidget(self.total_days_label)

        self.total_sessions_label = QLabel('总会话次数: 0')
        self.total_sessions_label.setStyleSheet("font-size: 13px; color: #7f8c8d; padding: 5px;")
        total_stats_layout.addWidget(self.total_sessions_label)
        total_stats_layout.addStretch()

        stats_container_layout.addLayout(total_stats_layout)

        today_layout.addWidget(stats_container)
        today_group.setLayout(today_layout)
        main_layout.addWidget(today_group)

        tab_widget.addTab(main_tab, "📊 主监控")

        # ============ 进程分析页面 ============
        analysis_tab = QWidget()
        analysis_layout = QVBoxLayout(analysis_tab)

        process_group = QGroupBox('🔍 系统Java进程分析')
        process_layout = QVBoxLayout()

        self.process_list = QListWidget()
        process_layout.addWidget(self.process_list)

        process_buttons = QHBoxLayout()

        refresh_process_btn = QPushButton('🔄 刷新进程列表')
        refresh_process_btn.clicked.connect(self.refresh_process_analysis)
        process_buttons.addWidget(refresh_process_btn)

        ignore_selected_btn = QPushButton('🚫 忽略选中进程')
        ignore_selected_btn.setObjectName('ignoreBtn')
        ignore_selected_btn.clicked.connect(self.ignore_selected_process)
        process_buttons.addWidget(ignore_selected_btn)

        process_buttons.addStretch()

        process_layout.addLayout(process_buttons)
        process_group.setLayout(process_layout)
        analysis_layout.addWidget(process_group)

        ignore_group = QGroupBox('📋 忽略进程列表')
        ignore_layout = QVBoxLayout()

        self.ignore_list = QListWidget()
        for process in self.ignored_processes:
            self.ignore_list.addItem(process)
        ignore_layout.addWidget(self.ignore_list)

        ignore_buttons = QHBoxLayout()

        remove_ignore_btn = QPushButton('✅ 移除忽略')
        remove_ignore_btn.clicked.connect(self.remove_ignored_process)
        ignore_buttons.addWidget(remove_ignore_btn)

        ignore_buttons.addStretch()

        ignore_layout.addLayout(ignore_buttons)
        ignore_group.setLayout(ignore_layout)
        analysis_layout.addWidget(ignore_group)

        tab_widget.addTab(analysis_tab, "🔍 进程分析")

        # ============ 日志页面 ============
        log_tab = QWidget()
        log_layout = QVBoxLayout(log_tab)

        # 实时日志显示
        log_group = QGroupBox('📋 实时日志（自动从系统日志捕获）')
        log_inner_layout = QVBoxLayout()

        # 日志级别过滤
        log_filter_layout = QHBoxLayout()
        log_filter_layout.addWidget(QLabel('日志级别:'))

        self.log_level_combo = QComboBox()
        self.log_level_combo.addItems(['DEBUG', 'INFO', 'WARNING', 'ERROR'])
        self.log_level_combo.setCurrentText('INFO')
        self.log_level_combo.currentTextChanged.connect(self.filter_logs)
        log_filter_layout.addWidget(self.log_level_combo)

        log_filter_layout.addStretch()

        # 自动滚动复选框
        self.auto_scroll_check = QCheckBox('自动滚动')
        self.auto_scroll_check.setChecked(True)
        log_filter_layout.addWidget(self.auto_scroll_check)

        log_inner_layout.addLayout(log_filter_layout)

        # 日志文本框 - 现在在这里创建
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setMinimumHeight(200)
        self.log_text.setStyleSheet("""
            QTextEdit {
                background-color: #1e1e1e;
                color: #d4d4d4;
                border: 1px solid #333;
                border-radius: 4px;
                font-family: 'Consolas', 'Courier New', monospace;
                font-size: 11px;
            }
        """)
        log_inner_layout.addWidget(self.log_text)

        # 日志按钮
        log_buttons = QHBoxLayout()

        clear_log_btn = QPushButton('🗑️ 清空显示')
        clear_log_btn.clicked.connect(self.clear_log_display)
        log_buttons.addWidget(clear_log_btn)

        export_log_btn = QPushButton('💾 导出日志')
        export_log_btn.setObjectName('exportLogBtn')
        export_log_btn.clicked.connect(self.export_logs)
        log_buttons.addWidget(export_log_btn)

        open_log_dir_btn = QPushButton('📂 打开日志目录')
        open_log_dir_btn.clicked.connect(self.open_log_directory)
        log_buttons.addWidget(open_log_dir_btn)

        log_buttons.addStretch()

        log_inner_layout.addLayout(log_buttons)
        log_group.setLayout(log_inner_layout)
        log_layout.addWidget(log_group)

        # 日志统计
        log_stats_group = QGroupBox('📊 日志统计')
        log_stats_layout = QHBoxLayout()

        self.log_count_label = QLabel('日志条数: 0')
        self.log_count_label.setStyleSheet("font-size: 12px; color: #7f8c8d;")
        log_stats_layout.addWidget(self.log_count_label)

        self.error_count_label = QLabel('错误: 0')
        self.error_count_label.setStyleSheet("font-size: 12px; color: #e74c3c;")
        log_stats_layout.addWidget(self.error_count_label)

        self.warning_count_label = QLabel('警告: 0')
        self.warning_count_label.setStyleSheet("font-size: 12px; color: #f39c12;")
        log_stats_layout.addWidget(self.warning_count_label)

        log_stats_layout.addStretch()

        log_stats_group.setLayout(log_stats_layout)
        log_layout.addWidget(log_stats_group)

        tab_widget.addTab(log_tab, "📋 日志")

        layout.addWidget(tab_widget)

        # 底部按钮
        button_layout = QHBoxLayout()

        refresh_btn = QPushButton('🔄 刷新显示')
        refresh_btn.setObjectName('refreshBtn')
        refresh_btn.clicked.connect(self.refresh_display)
        button_layout.addWidget(refresh_btn)

        analysis_btn = QPushButton('🔍 进程分析')
        analysis_btn.setObjectName('debugBtn')
        analysis_btn.clicked.connect(lambda: tab_widget.setCurrentIndex(1))
        button_layout.addWidget(analysis_btn)

        log_btn = QPushButton('📋 查看日志')
        log_btn.setObjectName('exportLogBtn')
        log_btn.clicked.connect(lambda: tab_widget.setCurrentIndex(2))
        button_layout.addWidget(log_btn)

        tray_btn = QPushButton('📌 最小化到托盘')
        tray_btn.setObjectName('trayBtn')
        tray_btn.clicked.connect(self.minimize_to_tray)
        button_layout.addWidget(tray_btn)

        button_layout.addStretch()

        clear_btn = QPushButton('🗑️ 清除今日记录')
        clear_btn.setObjectName('clearBtn')
        clear_btn.clicked.connect(self.clear_records)
        button_layout.addWidget(clear_btn)

        export_btn = QPushButton('📊 导出记录')
        export_btn.clicked.connect(self.export_records)
        button_layout.addWidget(export_btn)

        layout.addLayout(button_layout)

        self.statusBar().showMessage('检测间隔: 0.5秒 | 严格过滤模式 | 实时日志记录中')

        # 加载数据
        self.update_today_table()
        self.update_today_stats()
        self.update_total_stats()
        self.refresh_process_analysis()

        self.logger.info("UI初始化完成")

    def clear_log_display(self):
        """清空日志显示并重置计数器"""
        if self.log_text:
            self.log_text.clear()
        self.log_count = 0
        self.error_count = 0
        self.warning_count = 0
        if self.log_count_label:
            self.log_count_label.setText('日志条数: 0')
        if self.error_count_label:
            self.error_count_label.setText('错误: 0')
        if self.warning_count_label:
            self.warning_count_label.setText('警告: 0')
        self.logger.info("日志显示已清空")

    def append_log(self, message):
        """
        向UI日志窗口添加日志
        这个方法会被QtLogHandler自动调用
        """
        # 安全检查：确保UI组件已经创建
        if not self.log_text:
            return

        # 日志格式已经由handler处理，直接添加HTML格式化
        if 'ERROR' in message:
            formatted = f'<span style="color: #e74c3c;">{message}</span>'
            self.error_count += 1
        elif 'WARNING' in message or 'WARN' in message:
            formatted = f'<span style="color: #f39c12;">{message}</span>'
            self.warning_count += 1
        elif 'DEBUG' in message:
            formatted = f'<span style="color: #7f8c8d;">{message}</span>'
        else:
            formatted = f'<span style="color: #ecf0f1;">{message}</span>'

        self.log_text.append(formatted)
        self.log_count += 1

        # 更新统计
        if self.log_count_label:
            self.log_count_label.setText(f'日志条数: {self.log_count}')
        if self.error_count_label:
            self.error_count_label.setText(f'错误: {self.error_count}')
        if self.warning_count_label:
            self.warning_count_label.setText(f'警告: {self.warning_count}')

        # 自动滚动
        if self.auto_scroll_check and self.auto_scroll_check.isChecked():
            scrollbar = self.log_text.verticalScrollBar()
            scrollbar.setValue(scrollbar.maximum())

    def filter_logs(self, level):
        """根据级别过滤日志显示"""
        self.logger.debug(f"日志级别过滤器更改为: {level}")

    def export_logs(self):
        """导出日志"""
        if not self.log_text:
            return
        filename, _ = QFileDialog.getSaveFileName(
            self, '导出日志',
            f'java_tracker_logs_{datetime.now().strftime("%Y%m%d_%H%M%S")}.txt',
            '文本文件 (*.txt)')

        if filename:
            try:
                with open(filename, 'w', encoding='utf-8') as f:
                    f.write(self.log_text.toPlainText())
                self.logger.info(f"日志已导出到: {filename}")
                QMessageBox.information(self, '导出成功', f'日志已导出到:\n{filename}')
            except Exception as e:
                self.logger.error(f"导出日志失败: {e}")
                QMessageBox.critical(self, '导出失败', f'导出时出错:\n{str(e)}')

    def open_log_directory(self):
        """打开日志目录"""
        log_dir = os.path.abspath('logs')
        try:
            os.startfile(log_dir)
            self.logger.info(f"打开日志目录: {log_dir}")
        except Exception as e:
            self.logger.error(f"打开日志目录失败: {e}")

    def create_app_icon(self):
        """创建应用程序图标"""
        pixmap = QPixmap(32, 32)
        pixmap.fill(QColor('#3498db'))
        painter = QPainter(pixmap)
        painter.setPen(Qt.white)
        painter.setFont(QFont('Arial', 14, QFont.Bold))
        painter.drawText(pixmap.rect(), Qt.AlignCenter, 'J')
        painter.end()
        return QIcon(pixmap)

    def create_tray_icon(self):
        """创建系统托盘图标"""
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray_icon = QSystemTrayIcon(self)
            self.tray_icon.setIcon(self.create_app_icon())
            self.tray_icon.setToolTip('Java程序使用时间记录器\n实时日志记录中')
            tray_menu = QMenu()
            show_action = tray_menu.addAction('📂 显示主窗口')
            show_action.triggered.connect(self.show_window)
            stats_action = tray_menu.addAction('📊 查看统计')
            stats_action.triggered.connect(self.show_today_stats)
            tray_menu.addSeparator()
            quit_action = tray_menu.addAction('❌ 退出程序')
            quit_action.triggered.connect(self.quit_application)
            self.tray_icon.setContextMenu(tray_menu)
            self.tray_icon.activated.connect(self.tray_icon_activated)
            self.tray_icon.show()
            self.logger.info("系统托盘图标已创建")

    def tray_icon_activated(self, reason):
        """托盘图标激活事件"""
        if reason == QSystemTrayIcon.DoubleClick:
            self.show_window()

    def check_date_change(self):
        """检查是否跨天"""
        today = datetime.now().strftime('%Y-%m-%d')
        if today != self.current_date:
            self.logger.info(f"检测到跨天: {self.current_date} -> {today}")
            old_date = self.current_date

            if self.daily_records:
                self.all_records[old_date] = self.daily_records.copy()
                self.logger.info(f"归档昨日记录: {old_date}, 会话数: {len(self.daily_records)}")

            self.daily_records = []
            self.current_date = today

            if self.java_session_active:
                old_start = self.java_session_start
                old_processes = self.session_process_names.copy()
                old_name = self.current_session_name

                midnight = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
                if old_start < midnight:
                    duration_to_midnight = midnight - old_start
                    if duration_to_midnight.total_seconds() >= 1:
                        record = {
                            'name': old_name,
                            'start_time': old_start.strftime('%H:%M:%S'),
                            'end_time': '23:59:59',
                            'duration_seconds': duration_to_midnight.total_seconds(),
                            'process_count': len(old_processes),
                            'processes': list(old_processes)
                        }
                        if old_date in self.all_records:
                            self.all_records[old_date].append(record)
                        else:
                            self.all_records[old_date] = [record]

                        old_filename = f'java_time_records_{old_date}.json'
                        with open(old_filename, 'w', encoding='utf-8') as f:
                            json.dump(self.all_records[old_date], f, ensure_ascii=False, indent=2)

                        self.logger.info(
                            f"跨天分割会话: {old_name}, 时长: {duration_to_midnight.total_seconds():.0f}秒")

                self.java_session_start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)

                if self.tray_icon:
                    self.tray_icon.showMessage(
                        '跨天检测',
                        f'已进入新的一天 ({today})\nJava会话持续计时中...',
                        QSystemTrayIcon.Information,
                        3000
                    )

            self.signal_update_status.emit()
            self.signal_update_display.emit()
            return True
        return False

    def refresh_process_analysis(self):
        """刷新进程分析"""
        self.logger.debug("刷新进程分析")
        self.process_list.clear()
        try:
            all_processes = []
            for proc in psutil.process_iter(['pid', 'name', 'cmdline', 'exe', 'create_time']):
                try:
                    proc_info = proc.info
                    proc_name = proc_info['name'].lower()
                    cmdline = ' '.join(proc_info['cmdline'] if proc_info['cmdline'] else []).lower()
                    is_java_related = any([
                        'java' in proc_name,
                        'java' in cmdline,
                        '.jar' in cmdline,
                        '-jar' in cmdline,
                        'javaw' in proc_name,
                        'javaw' in cmdline
                    ])
                    if is_java_related:
                        should_detect = self.is_java_process(proc_info)
                        exe_path = proc_info.get('exe', 'N/A')
                        process_info = {
                            'pid': proc_info['pid'],
                            'name': proc_info['name'],
                            'cmdline': cmdline[:200],
                            'exe': exe_path if exe_path else 'N/A',
                            'detected': should_detect,
                            'reason': self.get_detection_reason(proc_info)
                        }
                        all_processes.append(process_info)
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue

            for proc in all_processes:
                status = "✅ 检测" if proc['detected'] else "❌ 过滤"
                item_text = f"{status} | PID: {proc['pid']} | {proc['name']} | {proc['reason']}"
                item = QListWidgetItem(item_text)
                item.setData(Qt.UserRole, proc)
                if proc['detected']:
                    item.setForeground(QColor('#27ae60'))
                else:
                    item.setForeground(QColor('#e74c3c'))
                self.process_list.addItem(item)

            detected_count = len([p for p in all_processes if p['detected']])
            filtered_count = len([p for p in all_processes if not p['detected']])
            self.process_count_label.setText(f'Java进程: {detected_count} | 已过滤: {filtered_count}')
            self.logger.debug(f"进程分析完成: 检测={detected_count}, 过滤={filtered_count}")
        except Exception as e:
            self.logger.error(f"刷新进程分析失败: {e}")
            self.process_list.addItem(f"❌ 扫描错误: {e}")

    def get_detection_reason(self, proc_info):
        """获取检测原因说明"""
        proc_name = proc_info['name'].lower()
        cmdline = ' '.join(proc_info['cmdline'] if proc_info['cmdline'] else []).lower()
        if proc_name in self.ignored_processes:
            return "在忽略列表中"
        if proc_name in ['jusched.exe', 'jucheck.exe']:
            return "Java更新程序（已忽略）"
        if 'java' in proc_name and ('update' in cmdline or 'scheduler' in cmdline):
            return "Java更新服务（已忽略）"
        if '.jar' in cmdline or '-jar' in cmdline:
            if '-jar' in cmdline:
                parts = cmdline.split('-jar')
                if len(parts) > 1:
                    jar_name = parts[1].strip().split()[0]
                    return f"运行JAR: {os.path.basename(jar_name)}"
            return "运行JAR文件"
        for app in self.allowed_java_apps:
            if app in cmdline:
                return f"Java应用: {app}"
        if proc_name in ['java.exe', 'javaw.exe', 'java', 'javaw']:
            return "Java运行时进程"
        return "其他Java相关进程"

    def ignore_selected_process(self):
        """忽略选中的进程"""
        selected_item = self.process_list.currentItem()
        if selected_item:
            proc_data = selected_item.data(Qt.UserRole)
            if proc_data:
                proc_name = proc_data['name'].lower()
                if proc_name not in self.ignored_processes:
                    self.ignored_processes.append(proc_name)
                    self.ignore_list.addItem(proc_name)
                    self.refresh_process_analysis()
                    self.logger.info(f"添加忽略进程: {proc_name}")
                    QMessageBox.information(self, '已添加',
                                            f'进程 "{proc_data["name"]}" 已添加到忽略列表。\n该进程将不再被检测。')

    def remove_ignored_process(self):
        """移除忽略的进程"""
        selected_item = self.ignore_list.currentItem()
        if selected_item:
            proc_name = selected_item.text()
            if proc_name in self.ignored_processes:
                self.ignored_processes.remove(proc_name)
                self.ignore_list.takeItem(self.ignore_list.row(selected_item))
                self.refresh_process_analysis()
                self.logger.info(f"移除忽略进程: {proc_name}")
                QMessageBox.information(self, '已移除',
                                        f'进程 "{proc_name}" 已从忽略列表中移除。')

    def is_java_process(self, proc_info):
        """严格判断是否是Java进程"""
        proc_name = proc_info['name'].lower()
        cmdline = ' '.join(proc_info['cmdline'] if proc_info['cmdline'] else []).lower()
        if proc_name in self.ignored_processes:
            return False
        system_processes = [
            'jusched.exe', 'jucheck.exe', 'java-rmi.exe',
            'javaws.exe', 'jp2launcher.exe', 'javacpl.exe'
        ]
        if proc_name in system_processes:
            return False
        update_keywords = [
            'java update', 'javaupdate', 'javautil',
            'scheduler', 'autoupdate', 'jucheck',
            'java control panel', 'javacpl'
        ]
        if any(keyword in cmdline for keyword in update_keywords):
            return False
        java_app_indicators = [
            '.jar', '-jar', 'minecraft', 'mc',
            'idea', 'eclipse', 'netbeans', 'intellij'
        ]
        has_java_app = any(indicator in cmdline for indicator in java_app_indicators)
        is_java_runtime = proc_name in ['java.exe', 'java']
        if proc_name == 'javaw.exe':
            try:
                if 'pid' in proc_info:
                    proc = psutil.Process(proc_info['pid'])
                    exe_path = proc.exe().lower()
                    if 'windows' in exe_path or 'system32' in exe_path:
                        return False
                    if has_java_app:
                        return True
                    return False
            except:
                return False
        if is_java_runtime:
            return has_java_app or '-cp' in cmdline or '-classpath' in cmdline
        if 'java' in proc_name and proc_name not in system_processes:
            return has_java_app
        return False

    def find_java_processes(self):
        """查找所有Java进程"""
        java_procs = []
        try:
            for proc in psutil.process_iter(['pid', 'name', 'cmdline', 'create_time']):
                try:
                    proc_info = proc.info
                    if self.is_java_process(proc_info):
                        java_procs.append(proc_info)
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue
        except Exception as e:
            self.logger.error(f"查找Java进程失败: {e}")
        return java_procs

    def get_process_display_name(self, proc_info):
        """获取进程的显示名称"""
        cmdline = ' '.join(proc_info['cmdline'] if proc_info['cmdline'] else [])
        if '-jar' in cmdline:
            parts = cmdline.split('-jar')
            if len(parts) > 1:
                jar_part = parts[1].strip().split()[0]
                jar_name = os.path.basename(jar_part)
                return f"🎮 {jar_name}"
        if 'minecraft' in cmdline.lower():
            return "🎮 Minecraft"
        elif 'idea' in cmdline.lower() or 'intellij' in cmdline.lower():
            return "💡 IntelliJ IDEA"
        elif 'eclipse' in cmdline.lower():
            return "🔧 Eclipse"
        elif 'netbeans' in cmdline.lower():
            return "📝 NetBeans"
        return f"Java程序 (PID: {proc_info['pid']})"

    def start_monitoring(self):
        """开始监控"""
        self.logger.info("启动监控线程")
        self.monitor_thread = threading.Thread(target=self.monitor_loop, daemon=True)
        self.monitor_thread.start()

    def monitor_loop(self):
        """监控循环"""
        self.logger.info("监控循环开始")
        while self.running:
            try:
                self.check_date_change()

                current_java_procs = self.find_java_processes()
                current_pids = {proc['pid'] for proc in current_java_procs}
                current_process_count = len(current_java_procs)

                new_processes = []
                for proc in current_java_procs:
                    pid = proc['pid']
                    if pid not in self.java_processes:
                        display_name = self.get_process_display_name(proc)
                        self.java_processes[pid] = {
                            'info': proc,
                            'start_time': datetime.now(),
                            'display_name': display_name
                        }
                        new_processes.append(display_name)
                        self.logger.info(f"检测到新Java进程: {display_name} (PID: {pid})")

                closed_pids = set(self.java_processes.keys()) - current_pids
                closed_processes = []
                for pid in closed_pids:
                    if pid in self.java_processes:
                        closed_processes.append(self.java_processes[pid]['display_name'])
                        self.logger.info(f"Java进程已关闭: {self.java_processes[pid]['display_name']} (PID: {pid})")
                        del self.java_processes[pid]

                if current_process_count > 0 and not self.java_session_active:
                    self.start_java_session()
                    self.logger.info(f"Java会话开始: {self.current_session_name}")
                    if self.tray_icon and new_processes:
                        self.tray_icon.showMessage(
                            'Java会话开始',
                            f'检测到Java程序启动:\n{new_processes[0]}\n开始计时...',
                            QSystemTrayIcon.Information,
                            2000
                        )
                    self.signal_update_status.emit()

                elif current_process_count == 0 and self.java_session_active:
                    self.end_java_session()
                    self.logger.info("Java会话结束")
                    self.signal_update_status.emit()

                elif current_process_count > 0 and self.java_session_active:
                    for proc_data in self.java_processes.values():
                        self.session_process_names.add(proc_data['display_name'])
                    if len(self.session_process_names) > 0:
                        names_list = list(self.session_process_names)
                        if len(names_list) == 1:
                            self.current_session_name = names_list[0]
                        else:
                            self.current_session_name = f"Java会话({len(names_list)}个进程)"
                    if new_processes or closed_processes:
                        self.signal_update_status.emit()

                self.signal_update_display.emit()
                self.update_tray_tooltip()
                time.sleep(0.5)

            except Exception as e:
                self.logger.error(f"监控循环错误: {e}", exc_info=True)
                time.sleep(1)

    def update_tray_tooltip(self):
        """更新托盘工具提示"""
        if self.tray_icon:
            today_seconds = self.calculate_today_total_seconds()
            total_seconds = self.calculate_total_seconds()
            today_hours = int(today_seconds // 3600)
            today_minutes = int((today_seconds % 3600) // 60)
            total_hours = int(total_seconds // 3600)
            total_minutes = int((total_seconds % 3600) // 60)
            if self.java_session_active and self.java_session_start:
                current_duration = datetime.now() - self.java_session_start
                session_hours = current_duration.seconds // 3600
                session_minutes = (current_duration.seconds % 3600) // 60
                tooltip = f'Java程序使用时间记录器\n今日: {today_hours}小时{today_minutes}分钟\n总计: {total_hours}小时{total_minutes}分钟\n当前会话: {session_hours}小时{session_minutes}分钟'
            else:
                tooltip = f'Java程序使用时间记录器\n今日: {today_hours}小时{today_minutes}分钟\n总计: {total_hours}小时{total_minutes}分钟'
            self.tray_icon.setToolTip(tooltip)

    def update_status(self):
        """更新状态显示"""
        count = len(self.java_processes)
        if self.java_session_active:
            self.session_status_label.setText('Java会话: 运行中')
            self.session_status_label.setStyleSheet("color: #27ae60; font-weight: bold; font-size: 12px;")
            if self.java_session_start:
                current_time = datetime.now()
                duration = current_time - self.java_session_start
                hours = duration.seconds // 3600
                minutes = (duration.seconds % 3600) // 60
                self.session_duration_label.setText(f'已持续: {hours}小时{minutes}分钟')
            if count > 0:
                processes_list = [data['display_name'] for data in self.java_processes.values()]
                self.running_processes_label.setText('运行中: ' + ' | '.join(processes_list))
                self.status_indicator.setStyleSheet("color: #27ae60; font-size: 16px;")
                self.status_label.setText('监控运行中 - 检测到Java程序')
                self.status_label.setStyleSheet("color: #27ae60; font-weight: bold; font-size: 13px;")
        else:
            self.session_status_label.setText('Java会话: 未运行')
            self.session_status_label.setStyleSheet("color: #7f8c8d; font-weight: bold; font-size: 12px;")
            self.session_duration_label.setText('')
            self.running_processes_label.setText('暂无运行中的Java程序')
            self.status_indicator.setStyleSheet("color: #f39c12; font-size: 16px;")
            self.status_label.setText('监控运行中 - 等待Java程序启动')
            self.status_label.setStyleSheet("color: #f39c12; font-weight: bold; font-size: 13px;")

    def update_display(self):
        """更新显示"""
        self.update_today_table()
        self.update_today_stats()
        self.update_total_stats()

    def update_today_table(self):
        """更新今日记录表格"""
        self.today_table.blockSignals(True)
        self.today_table.setRowCount(len(self.daily_records))
        for i, record in enumerate(self.daily_records):
            name_item = QTableWidgetItem(record.get('name', 'Java程序'))
            self.today_table.setItem(i, 0, name_item)
            self.today_table.setItem(i, 1, QTableWidgetItem(record['start_time']))
            self.today_table.setItem(i, 2, QTableWidgetItem(record['end_time']))
            duration = timedelta(seconds=record['duration_seconds'])
            hours = duration.seconds // 3600
            minutes = (duration.seconds % 3600) // 60
            seconds = duration.seconds % 60
            if hours > 0:
                time_str = f"{hours}小时{minutes}分钟{seconds}秒"
            elif minutes > 0:
                time_str = f"{minutes}分钟{seconds}秒"
            else:
                time_str = f"{seconds}秒"
            duration_item = QTableWidgetItem(time_str)
            duration_item.setTextAlignment(Qt.AlignCenter)
            self.today_table.setItem(i, 3, duration_item)
            process_count = record.get('process_count', 1)
            count_item = QTableWidgetItem(str(process_count))
            count_item.setTextAlignment(Qt.AlignCenter)
            self.today_table.setItem(i, 4, count_item)
        self.today_table.blockSignals(False)
        if self.today_table.rowCount() > 0:
            self.today_table.scrollToBottom()

    def update_debug_info(self, info):
        """更新调试信息"""
        pass  # 保留方法但不再使用单独的调试窗口

    def minimize_to_tray(self):
        """最小化到系统托盘"""
        if self.tray_icon and self.tray_icon.isVisible():
            self.hide()
            self.is_minimized_to_tray = True
            self.logger.info("窗口最小化到系统托盘")

    def show_window(self):
        """显示主窗口"""
        self.show()
        self.raise_()
        self.activateWindow()
        self.is_minimized_to_tray = False
        self.logger.info("恢复主窗口")

    def show_today_stats(self):
        """显示统计信息"""
        today_seconds = self.calculate_today_total_seconds()
        total_seconds = self.calculate_total_seconds()
        today_hours = int(today_seconds // 3600)
        today_minutes = int((today_seconds % 3600) // 60)
        total_hours = int(total_seconds // 3600)
        total_minutes = int((total_seconds % 3600) // 60)
        total_days = len(self.all_records)
        if self.daily_records:
            total_days += 1
        total_sessions = sum(len(records) for records in self.all_records.values())
        total_sessions += len(self.daily_records)
        msg = f"📊 Java使用统计\n\n"
        msg += f"📅 今日: {today_hours}小时 {today_minutes}分钟\n"
        msg += f"📈 历史总计: {total_hours}小时 {total_minutes}分钟\n"
        msg += f"📅 统计天数: {total_days}天\n"
        msg += f"📝 总会话: {total_sessions}次"
        self.logger.info(f"显示统计: 今日={today_hours}h{today_minutes}m, 总计={total_hours}h{total_minutes}m")
        if self.tray_icon:
            self.tray_icon.showMessage('使用统计', msg, QSystemTrayIcon.Information, 5000)
        else:
            QMessageBox.information(self, '使用统计', msg)

    def quit_application(self):
        """退出应用程序"""
        self.logger.info("正在退出应用程序...")
        self.running = False
        self.end_java_session()
        self.save_today_records()
        self.logger.info("记录已保存，程序退出")
        if self.tray_icon:
            self.tray_icon.hide()
        QApplication.quit()

    def load_today_records(self):
        """加载今日记录"""
        today = datetime.now().strftime('%Y-%m-%d')
        filename = f'java_time_records_{today}.json'
        records = self.load_records_from_file(filename)
        self.logger.debug(f"加载今日记录: {len(records)}条")
        return records

    def load_all_records(self):
        """加载所有历史记录（不包括今日）"""
        all_records = {}
        today = datetime.now().strftime('%Y-%m-%d')
        today_filename = f'java_time_records_{today}.json'
        record_files = glob.glob('java_time_records_*.json')
        for file in record_files:
            if file == today_filename:
                continue
            date_str = file.replace('java_time_records_', '').replace('.json', '')
            records = self.load_records_from_file(file)
            if records:
                all_records[date_str] = records
        self.logger.info(f"加载历史记录: {len(all_records)}天, 文件数: {len(record_files)}")
        return all_records

    def load_records_from_file(self, filename):
        """从文件加载记录"""
        if os.path.exists(filename):
            try:
                with open(filename, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except Exception as e:
                self.logger.error(f"加载文件失败 {filename}: {e}")
                return []
        return []

    def save_today_records(self):
        """保存今日记录"""
        today = datetime.now().strftime('%Y-%m-%d')
        filename = f'java_time_records_{today}.json'
        try:
            with open(filename, 'w', encoding='utf-8') as f:
                json.dump(self.daily_records, f, ensure_ascii=False, indent=2)
            self.logger.debug(f"保存今日记录: {filename}, {len(self.daily_records)}条")
        except Exception as e:
            self.logger.error(f"保存记录失败: {e}")

    def calculate_today_total_seconds(self):
        """计算今日总秒数"""
        total_seconds = 0
        for record in self.daily_records:
            total_seconds += record['duration_seconds']
        if self.java_session_active and self.java_session_start:
            current_time = datetime.now()
            current_duration = (current_time - self.java_session_start).total_seconds()
            total_seconds += current_duration
        return total_seconds

    def calculate_total_seconds(self):
        """计算所有天的总秒数"""
        total_seconds = 0
        for date_str, records in self.all_records.items():
            for record in records:
                total_seconds += record['duration_seconds']
        total_seconds += self.calculate_today_total_seconds()
        return total_seconds

    def update_today_stats(self):
        """更新今日统计显示"""
        today_seconds = self.calculate_today_total_seconds()
        hours = int(today_seconds // 3600)
        minutes = int((today_seconds % 3600) // 60)
        self.today_time_label.setText(f'今日使用时长: {hours}小时 {minutes}分钟')
        self.today_session_count_label.setText(f'今日会话次数: {len(self.daily_records)}')

    def update_total_stats(self):
        """更新总统计显示"""
        total_seconds = self.calculate_total_seconds()
        hours = int(total_seconds // 3600)
        minutes = int((total_seconds % 3600) // 60)
        total_days = len(self.all_records)
        if self.daily_records or self.java_session_active:
            total_days += 1
        total_sessions = sum(len(records) for records in self.all_records.values())
        total_sessions += len(self.daily_records)
        self.total_time_label.setText(f'历史总使用时长: {hours}小时 {minutes}分钟')
        self.total_days_label.setText(f'统计天数: {total_days}')
        self.total_sessions_label.setText(f'总会话次数: {total_sessions}')

    def start_java_session(self):
        """开始一个新的Java会话"""
        if not self.java_session_active:
            self.java_session_start = datetime.now()
            self.java_session_active = True
            self.session_process_names = set()
            for proc_data in self.java_processes.values():
                self.session_process_names.add(proc_data['display_name'])
            if self.session_process_names:
                self.current_session_name = ' & '.join(list(self.session_process_names)[:3])
                if len(self.session_process_names) > 3:
                    self.current_session_name += f' 等{len(self.session_process_names)}个程序'
            else:
                self.current_session_name = "Java程序"
            self.logger.info(f"开始Java会话: {self.current_session_name}")

    def end_java_session(self):
        """结束当前Java会话"""
        if self.java_session_active and self.java_session_start:
            end_time = datetime.now()
            duration = end_time - self.java_session_start
            if duration.total_seconds() >= 1:
                final_name = self.current_session_name
                if self.session_process_names:
                    names_list = list(self.session_process_names)
                    if len(names_list) > 1:
                        final_name = f"Java会话({len(names_list)}个进程)"
                record = {
                    'name': final_name,
                    'start_time': self.java_session_start.strftime('%H:%M:%S'),
                    'end_time': end_time.strftime('%H:%M:%S'),
                    'duration_seconds': duration.total_seconds(),
                    'process_count': len(self.session_process_names),
                    'processes': list(self.session_process_names)
                }
                self.daily_records.append(record)
                self.save_today_records()
                hours = int(duration.total_seconds() // 3600)
                minutes = int((duration.total_seconds() % 3600) // 60)
                self.logger.info(f"结束Java会话: {final_name}, 时长: {hours}小时{minutes}分钟")
            self.java_session_start = None
            self.java_session_active = False
            self.session_process_names = set()
            self.current_session_name = "Java程序"

    def refresh_display(self):
        """手动刷新显示"""
        self.logger.info("手动刷新显示")
        self.check_date_change()
        self.all_records = self.load_all_records()
        self.update_today_table()
        self.update_today_stats()
        self.update_total_stats()
        self.refresh_process_analysis()
        QMessageBox.information(self, '刷新完成', '显示已刷新！')

    def clear_records(self):
        """清除今日记录"""
        reply = QMessageBox.question(self, '确认清除',
                                     '确定要清除今天的所有记录吗？',
                                     QMessageBox.Yes | QMessageBox.No,
                                     QMessageBox.No)
        if reply == QMessageBox.Yes:
            if self.java_session_active:
                reply2 = QMessageBox.question(self, '活跃会话',
                                              '当前有正在运行的Java会话，是否先结束并保存？',
                                              QMessageBox.Yes | QMessageBox.No)
                if reply2 == QMessageBox.Yes:
                    self.end_java_session()
            self.daily_records = []
            self.save_today_records()
            self.update_today_table()
            self.update_today_stats()
            self.update_total_stats()
            self.logger.warning("今日记录已清除")
            QMessageBox.information(self, '清除完成', '今日记录已清除！')

    def export_records(self):
        """导出所有记录"""
        if not self.all_records and not self.daily_records:
            QMessageBox.warning(self, '无记录', '还没有任何使用记录！')
            return
        filename, _ = QFileDialog.getSaveFileName(
            self, '导出记录',
            f'java_usage_all_{datetime.now().strftime("%Y%m%d")}.txt',
            '文本文件 (*.txt)')
        if filename:
            try:
                with open(filename, 'w', encoding='utf-8') as f:
                    f.write('Java程序使用记录 - 全部历史\n')
                    f.write('=' * 60 + '\n')
                    f.write(f'导出时间: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}\n')
                    f.write('=' * 60 + '\n\n')
                    sorted_dates = sorted(self.all_records.keys())
                    total_all_seconds = 0
                    for date_str in sorted_dates:
                        records = self.all_records[date_str]
                        if not records:
                            continue
                        f.write(f'📅 {date_str}\n')
                        f.write('-' * 40 + '\n')
                        date_total = 0
                        for i, record in enumerate(records, 1):
                            duration = timedelta(seconds=record['duration_seconds'])
                            hours = duration.seconds // 3600
                            minutes = (duration.seconds % 3600) // 60
                            f.write(f'  {i}. {record.get("name", "Java程序")}\n')
                            f.write(f'     {record["start_time"]} - {record["end_time"]}\n')
                            f.write(f'     时长: {hours}小时{minutes}分钟\n')
                            date_total += record['duration_seconds']
                        date_hours = int(date_total // 3600)
                        date_minutes = int((date_total % 3600) // 60)
                        f.write(f'  当日总计: {date_hours}小时{date_minutes}分钟\n\n')
                        total_all_seconds += date_total
                    if self.daily_records:
                        f.write(f'📅 {datetime.now().strftime("%Y-%m-%d")} (今天)\n')
                        f.write('-' * 40 + '\n')
                        today_total = 0
                        for i, record in enumerate(self.daily_records, 1):
                            duration = timedelta(seconds=record['duration_seconds'])
                            hours = duration.seconds // 3600
                            minutes = (duration.seconds % 3600) // 60
                            f.write(f'  {i}. {record.get("name", "Java程序")}\n')
                            f.write(f'     {record["start_time"]} - {record["end_time"]}\n')
                            f.write(f'     时长: {hours}小时{minutes}分钟\n')
                            today_total += record['duration_seconds']
                        today_hours = int(today_total // 3600)
                        today_minutes = int((today_total % 3600) // 60)
                        f.write(f'  今日总计: {today_hours}小时{today_minutes}分钟\n\n')
                        total_all_seconds += today_total
                    f.write('=' * 60 + '\n')
                    total_hours = int(total_all_seconds // 3600)
                    total_minutes = int((total_all_seconds % 3600) // 60)
                    f.write(f'📊 总计: {total_hours}小时{total_minutes}分钟\n')
                self.logger.info(f"记录已导出到: {filename}")
                QMessageBox.information(self, '导出成功', f'记录已导出到:\n{filename}')
            except Exception as e:
                self.logger.error(f"导出记录失败: {e}")
                QMessageBox.critical(self, '导出失败', f'导出时出错:\n{str(e)}')

    def changeEvent(self, event):
        """窗口状态改变事件"""
        if event.type() == QEvent.WindowStateChange:
            if self.windowState() & Qt.WindowMinimized:
                if self.tray_icon and self.tray_icon.isVisible():
                    QTimer.singleShot(100, self.minimize_to_tray)
        super().changeEvent(event)

    def closeEvent(self, event):
        """关闭窗口时的处理"""
        if self.tray_icon and self.tray_icon.isVisible():
            reply = QMessageBox.question(
                self, '选择操作',
                '请选择要执行的操作：\n\n'
                '• 最小化到托盘 - 程序继续在后台监控\n'
                '• 退出程序 - 完全关闭程序',
                QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel,
                QMessageBox.Yes
            )
            if reply == QMessageBox.Yes:
                self.minimize_to_tray()
                event.ignore()
            elif reply == QMessageBox.No:
                self.quit_application()
                event.accept()
            else:
                event.ignore()
        else:
            self.quit_application()
            event.accept()


def main():
    app = QApplication(sys.argv)
    app.setStyle('Fusion')
    pixmap = QPixmap(32, 32)
    pixmap.fill(QColor('#3498db'))
    painter = QPainter(pixmap)
    painter.setPen(Qt.white)
    painter.setFont(QFont('Arial', 14, QFont.Bold))
    painter.drawText(pixmap.rect(), Qt.AlignCenter, 'J')
    painter.end()
    app_icon = QIcon(pixmap)
    app.setWindowIcon(app_icon)
    try:
        import psutil
    except ImportError:
        QMessageBox.critical(None, '错误',
                             '需要安装psutil库。\n\n请运行命令:\npip install psutil PyQt5')
        sys.exit(1)
    app.setQuitOnLastWindowClosed(False)
    window = JavaTimeTracker()
    window.show()
    sys.exit(app.exec_())


if __name__ == '__main__':
    main()



'''
此程序由B站锦钰龙主持编写；
代码由deepseek-V4pro编写；
此程序适用于记录所有JAVA版Minecraft使用时间；
此程序没有任何版权问题；
此程序可能出现判断错误可以手动删除；
给个一键三连吧~
感谢大家的支持！！！
'''