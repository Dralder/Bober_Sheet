import sys
import socket
import threading
import json
import uuid
import hashlib
import os
import base64
import time
import ctypes
from PyQt6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
                             QHBoxLayout, QLabel, QPushButton, QTableWidget,
                             QMessageBox, QLineEdit, QFrame, QStackedWidget,
                             QTableWidgetItem, QAbstractItemView, QTabWidget,
                             QColorDialog, QInputDialog, QFileDialog, QSizePolicy, QMenu,
                             QDialog, QFontComboBox, QSpinBox, QCheckBox, QDialogButtonBox, QHeaderView)
from PyQt6.QtCore import Qt, pyqtSignal, QTimer, QBuffer, QIODevice, QByteArray, QItemSelectionModel
from PyQt6.QtGui import QColor, QFont, QPixmap, QIcon, QBrush

def set_app_id():
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("bobersheet.client.1.0")
    except Exception:
        pass

def resource_path(name):
    base = getattr(sys, "_MEIPASS", os.path.abspath("."))
    return os.path.join(base, name)

set_app_id()

STYLESHEET = """
QWidget { background-color: #202020; color: #E0E0E0; font-family: Consolas; font-size: 13px; }
QFrame { background-color: #2A2A2D; border: none; border-radius: 8px; }
QTableWidget, QTabWidget::pane { background-color: #2A2A2D; border: none; border-radius: 8px; gridline-color: #575757; }
QLineEdit { background-color: #202020; border: 1px solid #575757; border-radius: 5px; padding: 6px; color: #E0E0E0; }
QSpinBox, QFontComboBox { background-color: #202020; color: #E0E0E0; }
QPushButton { background-color: #7B2CBF; border: none; border-radius: 5px; padding: 8px; color: #E0E0E0; font-weight: bold; }
QPushButton:hover { background-color: #9D4EDD; }
QPushButton:disabled { background-color: #575757; color: #8A8A8A; }
QHeaderView::section { background-color: #202020; color: #7B2CBF; border: none; border-bottom: 1px solid #575757; border-right: 1px solid #575757; padding: 4px; font-weight: bold; }
QTabBar::tab { background: #2A2A2D; border: 1px solid #575757; padding: 6px 12px; color: #E0E0E0; border-radius: 4px; margin-right: 2px;}
QTabBar::tab:selected { background: #7B2CBF; border: none; font-weight: bold; }
QMenu { background-color: #2A2A2D; border: 1px solid #575757; }
QMenu::item:selected { background-color: #7B2CBF; }
"""

def get_hwid():
    mac = uuid.getnode()
    return hashlib.sha256(str(mac).encode('utf-8')).hexdigest()[:10]

def get_column_letter(col_idx):
    result = ""
    while col_idx >= 0:
        result = chr(col_idx % 26 + 65) + result
        col_idx = col_idx // 26 - 1
    return result

class FontDialog(QDialog):
    def __init__(self, current_family="Consolas", current_size=13, current_bold=False, current_color="#E0E0E0", parent=None):
        super().__init__(parent)
        self.setWindowTitle("Font Editor")
        self.setStyleSheet(STYLESHEET)
        self.selected_color = current_color
        layout = QVBoxLayout(self)
        
        self.font_combo = QFontComboBox()
        self.font_combo.setCurrentFont(QFont(current_family))
        layout.addWidget(QLabel("Font Family:"))
        layout.addWidget(self.font_combo)
        
        self.size_spin = QSpinBox()
        self.size_spin.setRange(8, 72)
        self.size_spin.setMinimum(8)
        self.size_spin.setValue(current_size)
        layout.addWidget(QLabel("Font Size:"))
        layout.addWidget(self.size_spin)
        
        self.bold_check = QCheckBox("Bold")
        self.bold_check.setChecked(current_bold)
        layout.addWidget(self.bold_check)

        layout.addWidget(QLabel("Text Color:"))
        color_row = QHBoxLayout()
        self.color_btn = QPushButton("Choose Color")
        self.color_btn.clicked.connect(self.pick_color)
        self.color_label = QLabel(self.selected_color)
        self.color_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.color_label.setStyleSheet(f"background-color: {self.selected_color}; border: 1px solid #575757; padding: 6px;")
        color_row.addWidget(self.color_btn)
        color_row.addWidget(self.color_label)
        layout.addLayout(color_row)
        
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)

    def pick_color(self):
        color = QColorDialog.getColor(QColor(self.selected_color), self, "Select Text Color")
        if color.isValid():
            self.selected_color = color.name()
            self.color_label.setText(self.selected_color)
            self.color_label.setStyleSheet(f"background-color: {self.selected_color}; border: 1px solid #575757; padding: 6px;")

class ImageLabel(QLabel):
    def __init__(self, pixmap):
        super().__init__()
        self._pixmap = pixmap
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)

    def resizeEvent(self, event):
        if not self._pixmap.isNull():
            self.setPixmap(self._pixmap.scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        super().resizeEvent(event)

class ClientApp(QMainWindow):
    connection_successful = pyqtSignal()
    connection_failed = pyqtSignal(str)
    connection_lost = pyqtSignal()
    users_updated = pyqtSignal(dict)
    sheet_data_received = pyqtSignal(dict)
    role_updated = pyqtSignal(str)
    server_info_received = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Bober Sheet")
        self.setWindowIcon(QIcon(resource_path("client.ico")))
        self.setStyleSheet(STYLESHEET)
        self.user_id = get_hwid()
        self.client_socket = None
        self.is_connected = False
        self.intentional_disconnect = False
        self.role = "User"
        self.server_name = ""
        self.sheet_data = {}
        self.is_updating_ui = False
        self.recv_buffer = b""
        self.settings = {}
        
        self.current_ip = ""
        self.current_port = 5050
        self.current_username = ""
        self.current_key = ""

        self.save_dir = os.path.join(os.environ.get('APPDATA', ''), 'Dralder')
        self.save_file = os.path.join(self.save_dir, 'Bober_Sheet.json')
        
        self.reconnect_timer = QTimer(self)
        self.reconnect_timer.timeout.connect(self.attempt_reconnect)

        self.sync_timer = QTimer(self)
        self.sync_timer.setSingleShot(True)
        self.sync_timer.timeout.connect(lambda: self.send_update("Auto-sync resizing"))
        
        self.connection_successful.connect(self.show_main_interface)
        self.connection_failed.connect(self.show_error)
        self.connection_lost.connect(self.handle_disconnect)
        self.users_updated.connect(self.update_user_list)
        self.sheet_data_received.connect(self.build_sheets)
        self.role_updated.connect(self.set_role)
        self.server_info_received.connect(self.update_server_info)
        
        self.setup_ui()
        self.load_settings()

    def setup_ui(self):
        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)
        
        self.login_page = QWidget()
        login_layout = QVBoxLayout(self.login_page)
        login_frame = QFrame()
        frame_layout = QVBoxLayout(login_frame)
        
        frame_layout.addWidget(QLabel(f"Your ID: {self.user_id}"))
        
        self.username_input = QLineEdit()
        self.username_input.setPlaceholderText("Username")
        frame_layout.addWidget(self.username_input)
        
        self.ip_input = QLineEdit()
        self.ip_input.setPlaceholderText("Server IP")
        frame_layout.addWidget(self.ip_input)
        
        self.port_input = QLineEdit()
        self.port_input.setPlaceholderText("Server Port")
        frame_layout.addWidget(self.port_input)
        
        self.key_input = QLineEdit()
        self.key_input.setPlaceholderText("Server Key")
        self.key_input.setEchoMode(QLineEdit.EchoMode.Password)
        frame_layout.addWidget(self.key_input)
        
        self.conn_btn = QPushButton("Connect")
        self.conn_btn.clicked.connect(self.connect_to_server)
        frame_layout.addWidget(self.conn_btn)
        login_layout.addWidget(login_frame, alignment=Qt.AlignmentFlag.AlignCenter)
        self.stack.addWidget(self.login_page)

        self.main_page = QWidget()
        main_layout = QVBoxLayout(self.main_page)
        
        top_bar = QFrame()
        top_layout = QHBoxLayout(top_bar)
        self.status_indicator = QLabel("🟢 Connected")
        self.status_indicator.setStyleSheet("color: #00E676; font-weight: bold;")
        top_layout.addWidget(self.status_indicator)
        
        self.role_label = QLabel("Role: User")
        top_layout.addWidget(self.role_label)
        top_layout.addStretch()
        self.disconnect_btn = QPushButton("Disconnect")
        self.disconnect_btn.setStyleSheet("background-color: #BF360C;")
        self.disconnect_btn.clicked.connect(self.user_disconnect)
        top_layout.addWidget(self.disconnect_btn)
        main_layout.addWidget(top_bar)

        self.admin_toolbar = QFrame()
        admin_layout = QHBoxLayout(self.admin_toolbar)
        btn_add_sheet = QPushButton("Add Sheet")
        btn_add_sheet.clicked.connect(self.cmd_add_sheet)
        btn_font = QPushButton("Font Editor")
        btn_font.clicked.connect(self.cmd_set_font)
        btn_dim = QPushButton("Set Rows/Cols")
        btn_dim.clicked.connect(self.cmd_set_dimensions)
        
        for btn in [btn_add_sheet, btn_font, btn_dim]:
            admin_layout.addWidget(btn)
        self.admin_toolbar.setVisible(False)
        main_layout.addWidget(self.admin_toolbar)

        content_layout = QHBoxLayout()
        self.tabs = QTabWidget()
        self.tabs.setMovable(False)
        self.tabs.tabBar().tabMoved.connect(self.on_tab_moved)
        self.tabs.tabBar().setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tabs.tabBar().customContextMenuRequested.connect(self.show_tab_context_menu)
        content_layout.addWidget(self.tabs, stretch=3)
        
        right_panel_widget = QWidget()
        right_panel_layout = QVBoxLayout(right_panel_widget)
        right_panel_layout.setSpacing(0)
        right_panel_layout.setContentsMargins(0, 0, 0, 0)
        
        self.user_list_table = QTableWidget(0, 3)
        self.user_list_table.setHorizontalHeaderLabels(["User", "ID", "Role"])
        self.user_list_table.horizontalHeader().setStretchLastSection(True)
        self.user_list_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.user_list_table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.user_list_table.customContextMenuRequested.connect(self.show_user_table_menu)
        right_panel_layout.addWidget(self.user_list_table)
        made_by = QLabel('<b><font color="#7B2CBF">Made by Dralder</font>&nbsp;<font color="cyan">V1.0.0</font></b>')
        made_by.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        right_panel_layout.addWidget(made_by)
        
        content_layout.addWidget(right_panel_widget, stretch=1)
        main_layout.addLayout(content_layout)
        self.stack.addWidget(self.main_page)

    def load_settings(self):
        if os.path.exists(self.save_file):
            try:
                with open(self.save_file, 'r') as f:
                    self.settings = json.load(f)
            except: pass

        self.username_input.setText(self.settings.get('username', 'User'))
        self.ip_input.setText(self.settings.get('ip', '127.0.0.1'))
        self.port_input.setText(str(self.settings.get('port', 5050)))
        self.key_input.setText(self.settings.get('key', ''))

        geom = self.settings.get('geometry')
        if geom:
            if isinstance(geom, list) and len(geom) == 4:
                self.setGeometry(geom[0], geom[1], geom[2], geom[3])
            elif isinstance(geom, str):
                self.restoreGeometry(QByteArray.fromBase64(geom.encode('utf-8')))
        else:
            self.resize(1320, 680)

    def save_settings(self):
        if not os.path.exists(self.save_dir):
            os.makedirs(self.save_dir)
        
        self.settings['username'] = self.username_input.text()
        self.settings['ip'] = self.ip_input.text()
        self.settings['port'] = int(self.port_input.text() if self.port_input.text().isdigit() else 5050)
        self.settings['key'] = self.key_input.text()
        self.settings['geometry'] = self.saveGeometry().toBase64().data().decode('utf-8')
        
        try:
            with open(self.save_file, 'w') as f:
                json.dump(self.settings, f)
        except: pass

    def set_role(self, role):
        self.role = role
        self.role_label.setText(f"Role: {role}")
        is_admin = (role == "Admin")
        self.admin_toolbar.setVisible(is_admin)
        self.tabs.setMovable(is_admin)
        for i in range(self.tabs.count()):
            table = self.tabs.widget(i)
            if table:
                table.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked | QAbstractItemView.EditTrigger.EditKeyPressed if is_admin else QAbstractItemView.EditTrigger.NoEditTriggers)
                table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive if is_admin else QHeaderView.ResizeMode.Fixed)
                table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive if is_admin else QHeaderView.ResizeMode.Fixed)

    def connect_to_server(self):
        if not self.username_input.text().strip():
            QMessageBox.warning(self, "Input Error", "Please enter a username.")
            return
        
        self.save_settings()
        
        self.current_ip = self.ip_input.text()
        self.current_port = int(self.port_input.text() if self.port_input.text().isdigit() else 5050)
        self.current_username = self.username_input.text().strip()
        self.current_key = self.key_input.text()
        
        self.intentional_disconnect = False
        self.conn_btn.setText("Connecting...")
        self.conn_btn.setEnabled(False)
        self.recv_buffer = b""
        threading.Thread(target=self._connect_thread, daemon=True).start()

    def attempt_reconnect(self):
        if self.is_connected or self.intentional_disconnect:
            self.reconnect_timer.stop()
            return
        self.status_indicator.setText("🟡 Reconnecting...")
        self.status_indicator.setStyleSheet("color: #FFEA00; font-weight: bold;")
        threading.Thread(target=self._connect_thread, daemon=True).start()

    def read_full_message(self, sock):
        while b'\n<END>\n' not in self.recv_buffer:
            try:
                chunk = sock.recv(8192)
                if not chunk: return None
                self.recv_buffer += chunk
            except:
                return None
                
        parts = self.recv_buffer.split(b'\n<END>\n', 1)
        msg = parts[0]
        self.recv_buffer = parts[1] if len(parts) > 1 else b""
        return msg.decode('utf-8')

    def send_to_server(self, data_dict):
        if self.is_connected and self.client_socket:
            payload = json.dumps(data_dict) + "\n<END>\n"
            try:
                self.client_socket.sendall(payload.encode('utf-8'))
            except: pass

    def _connect_thread(self):
        try:
            self.client_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.client_socket.settimeout(5)
            self.client_socket.connect((self.current_ip, self.current_port))
            
            auth_payload = json.dumps({
                "user_id": self.user_id, 
                "username": self.current_username,
                "key": self.current_key
            }) + "\n<END>\n"
            self.client_socket.sendall(auth_payload.encode('utf-8'))
            
            resp = self.read_full_message(self.client_socket)
            if resp == "OK":
                self.is_connected = True
                self.client_socket.settimeout(None)
                self.connection_successful.emit()
                threading.Thread(target=self.receive_loop, daemon=True).start()
            elif resp == "BANNED":
                self.client_socket.close()
                self.connection_failed.emit("You are banned from this server.")
                self.intentional_disconnect = True
            else:
                self.client_socket.close()
                self.connection_failed.emit(resp or "Authentication Failed")
        except Exception as e:
            if not self.is_connected:
                self.connection_failed.emit(str(e))

    def receive_loop(self):
        while self.is_connected:
            try:
                msg = self.read_full_message(self.client_socket)
                if not msg: break
                data = json.loads(msg)
                
                if data.get("type") in ["KICKED", "BANNED"]:
                    self.intentional_disconnect = True
                    break

                if data.get("type") == "user_list":
                    self.users_updated.emit(data.get("users", {}))
                elif data.get("type") == "sheet_data":
                    self.sheet_data_received.emit(data.get("data", {}))
                elif data.get("type") == "role_update":
                    self.role_updated.emit(data.get("role", "User"))
                elif data.get("type") == "server_info":
                    self.server_info_received.emit(data.get("name", "Server"))
            except Exception: break
        self.connection_lost.emit()

    def build_sheets(self, data):
        self.is_updating_ui = True
        self.sheet_data = data
        
        sheet_order = self.sheet_data.get("sheet_order", list(self.sheet_data.get("sheets", {}).keys()))
        all_sheets_data = self.sheet_data.get("sheets", {})

        current_tabs = [self.tabs.tabText(i) for i in range(self.tabs.count())]
        needs_rebuild = current_tabs != sheet_order

        if needs_rebuild:
            current_idx = self.tabs.currentIndex()
            current_sn = self.tabs.tabText(current_idx) if current_idx >= 0 else None
            self.tabs.clear()
            
            for s_name in sheet_order:
                if s_name not in all_sheets_data:
                    continue
                s_data = all_sheets_data[s_name]
                table = QTableWidget(s_data.get("rows", 10), s_data.get("cols", 6))
                self._apply_table_formatting(table, s_data, s_name)
                self.tabs.addTab(table, s_name)
                
            if current_sn:
                try:
                    idx = sheet_order.index(current_sn)
                    self.tabs.setCurrentIndex(idx)
                except ValueError:
                    pass
        else:
            for i in range(self.tabs.count()):
                s_name = self.tabs.tabText(i)
                if s_name not in all_sheets_data: continue
                table = self.tabs.widget(i)
                s_data = all_sheets_data[s_name]
                
                if table.rowCount() != s_data.get("rows", 10):
                    table.setRowCount(s_data.get("rows", 10))
                if table.columnCount() != s_data.get("cols", 6):
                    table.setColumnCount(s_data.get("cols", 6))
                    
                self._apply_table_formatting(table, s_data, s_name, is_update=True)
                
        self.set_role(self.role)
        self.is_updating_ui = False

    def _apply_table_formatting(self, table, s_data, s_name, is_update=False):
        table.blockSignals(True)
        
        table.setHorizontalHeaderLabels([get_column_letter(i) for i in range(table.columnCount())])
        
        if not is_update:
            table.horizontalHeader().setDefaultSectionSize(150)
            table.verticalHeader().setDefaultSectionSize(45)
            table.horizontalHeader().setMinimumSectionSize(1)
            table.verticalHeader().setMinimumSectionSize(1)
            
            table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            table.customContextMenuRequested.connect(lambda pos, tn=s_name, t=table: self.show_cell_menu(pos, t, tn))
            
            table.cellChanged.connect(lambda r, c, tn=s_name, t=table: self.on_cell_changed(r, c, tn, t))
            table.horizontalHeader().sectionResized.connect(lambda logicalIndex, oldSize, newSize, tn=s_name: self.on_col_resized(tn, logicalIndex, newSize))
            table.verticalHeader().sectionResized.connect(lambda logicalIndex, oldSize, newSize, tn=s_name: self.on_row_resized(tn, logicalIndex, newSize))

        for col_str, width in s_data.get("col_widths", {}).items():
            if table.columnWidth(int(col_str)) != width:
                table.setColumnWidth(int(col_str), width)
        for row_str, height in s_data.get("row_heights", {}).items():
            if table.rowHeight(int(row_str)) != height:
                table.setRowHeight(int(row_str), height)
        
        table.clearContents()
        for r in range(table.rowCount()):
            for c in range(table.columnCount()):
                table.removeCellWidget(r, c)

        for cell_key, c_data in s_data.get("cells", {}).items():
            try:
                r, c = map(int, cell_key.split('_'))
                if r >= table.rowCount() or c >= table.columnCount(): continue

                item = QTableWidgetItem(c_data.get("text", ""))
                
                if c_data.get("bg"):
                    item.setBackground(QBrush(QColor(c_data["bg"])))
                
                font = QFont(c_data.get("font_family", "Consolas"))
                font.setPointSize(c_data.get("size", 13))
                font.setBold(c_data.get("bold", False))
                item.setFont(font)

                if c_data.get("text_color"):
                    item.setForeground(QBrush(QColor(c_data["text_color"])))

                table.setItem(r, c, item)

                if c_data.get("img"):
                    img_data = base64.b64decode(c_data["img"])
                    pixmap = QPixmap()
                    pixmap.loadFromData(img_data)
                    lbl = ImageLabel(pixmap)
                    table.setCellWidget(r, c, lbl)

            except (ValueError, TypeError, IndexError):
                continue
                
        table.blockSignals(False)
    
    def on_tab_moved(self, from_index, to_index):
        if self.is_updating_ui or self.role != "Admin": return
        new_order = [self.tabs.tabText(i) for i in range(self.tabs.count())]
        self.sheet_data["sheet_order"] = new_order
        self.send_update(log="Reordered sheets")

    def show_tab_context_menu(self, position):
        if self.role != "Admin": return
        index = self.tabs.tabBar().tabAt(position)
        if index < 0: return
        
        menu = QMenu()
        menu.setStyleSheet("QMenu { background-color: #2A2A2D; color: #E0E0E0; border: 1px solid #575757; } QMenu::item:selected { background-color: #7B2CBF; }")
        rename_action = menu.addAction("Rename")
        remove_action = menu.addAction("Remove")
        
        action = menu.exec(self.tabs.tabBar().mapToGlobal(position))
        
        if action == rename_action:
            self.cmd_rename_sheet(index)
        elif action == remove_action:
            self.cmd_remove_sheet(index)

    def show_cell_menu(self, pos, table, sheet_name):
        if self.role != "Admin": return
        r = table.rowAt(pos.y())
        c = table.columnAt(pos.x())
        if r < 0 or c < 0: return

        table.selectionModel().select(table.model().index(r, c), QItemSelectionModel.SelectionFlag.ClearAndSelect)

        cell_key = f"{r}_{c}"
        cell_data = self.sheet_data.get("sheets", {}).get(sheet_name, {}).get("cells", {}).get(cell_key, {})
        has_img = bool(cell_data.get("img"))
        has_bg = bool(cell_data.get("bg"))
        has_text = bool(cell_data.get("text"))

        menu = QMenu(self)
        
        rem_img_act = None
        set_img_act = None
        set_color_act = None
        rem_color_act = None
        font_act = None
        
        if has_img:
            rem_img_act = menu.addAction("Remove Image")
        else:
            set_img_act = menu.addAction("Set Image")

        if has_bg:
            rem_color_act = menu.addAction("Remove Color")
        else:
            set_color_act = menu.addAction("Set Color")

        if has_text and not has_img:
            font_act = menu.addAction("Font Editor")
            
        action = menu.exec(table.viewport().mapToGlobal(pos))
        
        if action:
            if action == rem_img_act:
                self.update_single_cell_attr(sheet_name, r, c, "img", None)
            elif action == set_img_act:
                self.cmd_set_image_for_cell(sheet_name, r, c)
            elif action == set_color_act:
                self.cmd_set_color()
            elif action == rem_color_act:
                self.update_single_cell_attr(sheet_name, r, c, "bg", None)
            elif action == font_act:
                self.cmd_set_font()

    def cmd_set_image_for_cell(self, sn, r, c):
        fname, _ = QFileDialog.getOpenFileName(self, "Image", "", "Images (*.png *.jpg *.jpeg)")
        if fname:
            pixmap = QPixmap(fname)
            if pixmap.width() > 1024 or pixmap.height() > 1024:
                pixmap = pixmap.scaled(1024, 1024, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            
            buffer = QBuffer()
            buffer.open(QIODevice.OpenModeFlag.WriteOnly)
            pixmap.save(buffer, "JPEG", 70)
            
            b64 = base64.b64encode(bytes(buffer.data())).decode('utf-8')
            self.update_single_cell_attr(sn, r, c, "img", b64)

    def update_single_cell_attr(self, sn, r, c, key, val):
        if sn not in self.sheet_data.get("sheets", {}): return
        ck = f"{r}_{c}"
        cell_data = self.sheet_data["sheets"][sn].setdefault("cells", {}).setdefault(ck, {})
        if val is None:
            if key in cell_data:
                del cell_data[key]
        else:
            cell_data[key] = val
        self.send_update(log=f"Updated {key} for cell {r},{c} on '{sn}'")
        self.build_sheets(self.sheet_data)

    def cmd_rename_sheet(self, index):
        sn = self.tabs.tabText(index)
        name, ok = QInputDialog.getText(self, "Rename", "New Name:", text=sn)
        if ok and name and name != sn:
            if name in self.sheet_data.get("sheets", {}):
                QMessageBox.warning(self, "Error", "A sheet with this name already exists.")
                return
            if sn not in self.sheet_data.get("sheets", {}):
                return
            self.sheet_data["sheets"][name] = self.sheet_data["sheets"].pop(sn)
            self.sheet_data["sheet_order"] = [name if item == sn else item for item in self.sheet_data["sheet_order"]]
            self.send_update(log=f"Renamed sheet '{sn}' to '{name}'")
            self.build_sheets(self.sheet_data)

    def cmd_remove_sheet(self, index):
        sheet_name = self.tabs.tabText(index)
        reply = QMessageBox.question(self, 'Confirm Remove', f"Are you sure you want to remove sheet '{sheet_name}'?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if reply == QMessageBox.StandardButton.Yes:
            if sheet_name in self.sheet_data.get("sheets", {}):
                del self.sheet_data["sheets"][sheet_name]
            if sheet_name in self.sheet_data.get("sheet_order", []):
                self.sheet_data["sheet_order"].remove(sheet_name)
            self.send_update(log=f"Removed sheet '{sheet_name}'")
            self.build_sheets(self.sheet_data)

    def on_col_resized(self, sheet_name, col, new_size):
        if self.is_updating_ui or self.role != "Admin": return
        self.sheet_data["sheets"][sheet_name]["col_widths"][str(col)] = new_size
        self.sync_timer.start(50)

    def on_row_resized(self, sheet_name, row, new_size):
        if self.is_updating_ui or self.role != "Admin": return
        self.sheet_data["sheets"][sheet_name]["row_heights"][str(row)] = new_size
        self.sync_timer.start(50)

    def on_cell_changed(self, row, col, sheet_name, table):
        if self.is_updating_ui or self.role != "Admin": return
        item = table.item(row, col)
        if not item: return
        
        cell_key = f"{row}_{col}"
        if sheet_name not in self.sheet_data.get("sheets", {}): return
        
        cells = self.sheet_data["sheets"][sheet_name].setdefault("cells", {})
        cell_data = cells.setdefault(cell_key, {})
        cell_data["text"] = item.text()
        
        self.send_update(log=f"Edited text at Row {row+1}, Col {col+1} on sheet '{sheet_name}'")

    def send_update(self, log="Updated sheet"):
        if self.role == "Admin" and self.is_connected:
            self.send_to_server({"type": "update_sheets", "data": self.sheet_data, "log": log})
            time.sleep(0.05)

    def current_table(self):
        return self.tabs.currentWidget()

    def current_sheet_name(self):
        return self.tabs.tabText(self.tabs.currentIndex())

    def update_cell_attr(self, key, val, log_msg="Updated cell attributes"):
        t = self.current_table()
        sn = self.current_sheet_name()
        if not t or not sn or self.role != "Admin": return
        
        sheet_cells = self.sheet_data["sheets"][sn].setdefault("cells", {})
        for idx in t.selectedIndexes():
            r, c = idx.row(), idx.column()
            ck = f"{r}_{c}"
            cell_data = sheet_cells.setdefault(ck, {})
            if val is None:
                if key in cell_data:
                    del cell_data[key]
            else:
                cell_data[key] = val
        self.send_update(log=log_msg)
        self.build_sheets(self.sheet_data)

    def cmd_add_sheet(self):
        name, ok = QInputDialog.getText(self, "New Sheet", "Name:")
        if ok and name:
            if name in self.sheet_data.get("sheets", {}):
                QMessageBox.warning(self, "Error", "A sheet with this name already exists.")
                return
            self.sheet_data["sheets"][name] = {"rows": 10, "cols": 6, "cells": {}, "col_widths": {}, "row_heights": {}}
            self.sheet_data["sheet_order"].append(name)
            self.send_update(log=f"Added new sheet: '{name}'")
            self.build_sheets(self.sheet_data)

    def cmd_set_color(self):
        sn = self.current_sheet_name()
        t = self.current_table()
        if not t or not sn or self.role != "Admin": return
        
        selected = t.selectedIndexes()
        if not selected: return
        
        first_idx = selected[0]
        ck = f"{first_idx.row()}_{first_idx.column()}"
        current_bg = self.sheet_data["sheets"][sn].get("cells", {}).get(ck, {}).get("bg", "#2A2A2D")
        
        color = QColorDialog.getColor(QColor(current_bg), self, "Select Color")
        if color.isValid():
            self.update_cell_attr("bg", color.name(), log_msg=f"Changed background color on sheet '{sn}'")
            t.clearSelection()

    def cmd_set_font(self):
        sn = self.current_sheet_name()
        t = self.current_table()
        if not t or not sn or self.role != "Admin": return
        
        selected = t.selectedIndexes()
        if not selected: return
        
        first_idx = selected[0]
        ck = f"{first_idx.row()}_{first_idx.column()}"
        cell_data = self.sheet_data["sheets"][sn].get("cells", {}).get(ck, {})
        
        c_family = cell_data.get("font_family", "Consolas")
        c_size = cell_data.get("size", 13)
        c_bold = cell_data.get("bold", False)
        c_color = cell_data.get("text_color", "#E0E0E0")

        dlg = FontDialog(c_family, c_size, c_bold, c_color, self)
        if dlg.exec():
            family = dlg.font_combo.currentFont().family()
            size = dlg.size_spin.value()
            bold = dlg.bold_check.isChecked()
            color = dlg.selected_color
            
            sheet_cells = self.sheet_data["sheets"][sn].setdefault("cells", {})
            for idx in t.selectedIndexes():
                r, c = idx.row(), idx.column()
                ck = f"{r}_{c}"
                cell_data = sheet_cells.setdefault(ck, {})
                cell_data["font_family"] = family
                cell_data["size"] = size
                cell_data["bold"] = bold
                cell_data["text_color"] = color
            self.send_update(log=f"Changed font on sheet '{sn}'")
            self.build_sheets(self.sheet_data)

    def cmd_set_dimensions(self):
        sn = self.current_sheet_name()
        if not sn: return
        
        current_rows = self.sheet_data["sheets"][sn].get("rows", 10)
        current_cols = self.sheet_data["sheets"][sn].get("cols", 6)
        
        r, ok1 = QInputDialog.getInt(self, "Set Dimensions", "Number of Rows:", current_rows, 1, 10000)
        if not ok1: return
        
        c, ok2 = QInputDialog.getInt(self, "Set Dimensions", "Number of Columns:", current_cols, 1, 10000)
        if not ok2: return

        self.sheet_data["sheets"][sn]["rows"] = r
        self.sheet_data["sheets"][sn]["cols"] = c
        self.send_update(log=f"Changed dimensions of '{sn}' to {r}x{c}")
        self.build_sheets(self.sheet_data)

    def update_server_info(self, name):
        self.server_name = name
        self.status_indicator.setText(f'🟢 Connected to <font color="#7B2CBF">[{name}]</font>')

    def show_main_interface(self):
        self.reconnect_timer.stop()
        if self.server_name:
            self.status_indicator.setText(f'🟢 Connected to <font color="#7B2CBF">[{self.server_name}]</font>')
        else:
            self.status_indicator.setText("🟢 Connected")
            self.status_indicator.setStyleSheet("color: #00E676; font-weight: bold;")
        self.conn_btn.setText("Connect")
        self.conn_btn.setEnabled(True)
        self.stack.setCurrentWidget(self.main_page)

    def show_error(self, msg):
        self.conn_btn.setText("Connect")
        self.conn_btn.setEnabled(True)
        if self.stack.currentWidget() == self.login_page:
            QMessageBox.critical(self, "Connection Error", f"Failed to connect:\n{msg}")

    def handle_disconnect(self):
        self.is_connected = False
        self.server_name = ""
        if self.client_socket:
            self.client_socket.close()
            self.client_socket = None
            
        if self.intentional_disconnect:
            self.stack.setCurrentWidget(self.login_page)
        else:
            self.status_indicator.setText("🔴 Disconnected (Timeout)")
            self.status_indicator.setStyleSheet("color: #FF1744; font-weight: bold;")
            self.user_list_table.setRowCount(0)
            if not self.reconnect_timer.isActive():
                self.reconnect_timer.start(3000)

    def user_disconnect(self):
        self.intentional_disconnect = True
        self.is_connected = False
        if self.client_socket:
            try: self.client_socket.close()
            except: pass
        self.handle_disconnect()

    def update_user_list(self, users):
        self.user_list_table.setRowCount(0)
        for uid, info in users.items():
            name = info.get("name", "Anonymous")
            role = info.get("role", "User")
            row = self.user_list_table.rowCount()
            self.user_list_table.insertRow(row)
            item_name = QTableWidgetItem(name)
            item_name.setData(Qt.ItemDataRole.UserRole, {"uid": uid, "role": role, "name": name})
            self.user_list_table.setItem(row, 0, item_name)
            self.user_list_table.setItem(row, 1, QTableWidgetItem(uid))
            display_role = f"✎ {role}" if role == "Admin" else role
            self.user_list_table.setItem(row, 2, QTableWidgetItem(display_role))

    def show_user_table_menu(self, pos):
        if self.role != "Admin": return
        item = self.user_list_table.itemAt(pos)
        if not item: return
        row = item.row()
        meta = self.user_list_table.item(row, 0).data(Qt.ItemDataRole.UserRole)
        if not meta: return
        if meta.get("role") == "Admin": return
        if meta.get("uid") == self.user_id: return

        menu = QMenu(self)
        kick_action = menu.addAction("Kick")
        ban_action = menu.addAction("Ban")
        action = menu.exec(self.user_list_table.viewport().mapToGlobal(pos))
        if action == kick_action:
            self.send_to_server({"type": "kick_user", "target_uid": meta.get("uid")})
        elif action == ban_action:
            self.send_to_server({"type": "ban_user", "target_uid": meta.get("uid")})

    def closeEvent(self, event):
        self.save_settings()
        self.user_disconnect()
        event.accept()

if __name__ == '__main__':
    set_app_id()
    app = QApplication(sys.argv)
    app.setApplicationName("Bober Sheet")
    app.setApplicationDisplayName("Bober Sheet")
    app.setWindowIcon(QIcon(resource_path("client.ico")))
    window = ClientApp()
    window.setWindowIcon(QIcon(resource_path("client.ico")))
    window.show()
    sys.exit(app.exec())
