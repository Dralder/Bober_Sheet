import sys
import socket
import threading
import json
import os
import ctypes
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
                             QHBoxLayout, QLabel, QPushButton, QLineEdit, QListWidget,
                             QMessageBox, QFrame, QListWidgetItem, QMenu, QTabWidget)
from PyQt6.QtCore import pyqtSignal, Qt, QByteArray

def set_app_id():
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("bobersheet.server.1.0")
    except Exception:
        pass

def resource_path(name):
    base = getattr(sys, "_MEIPASS", os.path.abspath("."))
    return os.path.join(base, name)

set_app_id()

STYLESHEET = """
QWidget { background-color: #202020; color: #E0E0E0; font-family: Consolas; font-size: 13px; }
QFrame { background-color: #2A2A2D; border: none; border-radius: 8px; padding: 10px; }
QLineEdit { background-color: #202020; border: 1px solid #575757; border-radius: 5px; padding: 6px; color: #E0E0E0; }
QPushButton { background-color: #7B2CBF; border: none; border-radius: 5px; padding: 8px; color: #E0E0E0; font-weight: bold; }
QPushButton:hover { background-color: #9D4EDD; }
QPushButton:disabled { background-color: #575757; color: #8A8A8A; }
QListWidget { background-color: #202020; border: 1px solid #575757; border-radius: 5px; padding: 5px; }
QMenu { background-color: #2A2A2D; border: 1px solid #575757; }
QMenu::item:selected { background-color: #7B2CBF; }
QTabWidget::pane { border: none; }
QTabBar::tab { background: #2A2A2D; border: 1px solid #575757; padding: 6px 12px; color: #E0E0E0; border-radius: 4px; margin-right: 2px;}
QTabBar::tab:selected { background: #7B2CBF; font-weight: bold; }
"""

class ServerApp(QMainWindow):
    log_signal = pyqtSignal(str)
    client_connected = pyqtSignal(object, str, str)
    client_disconnected = pyqtSignal(object)

    def __init__(self):
        super().__init__()
        self.setWindowIcon(QIcon("server.ico"))
        self.setStyleSheet(STYLESHEET)
        self.setWindowIcon(QIcon(resource_path("server.ico")))

        self.server_socket = None
        self.is_running = False
        self.clients = {}
        self.current_server_key = ""
        self.sheet_data = {
            "sheet_order": ["Home"],
            "sheets": {
                "Home": {
                    "rows": 10, "cols": 6, "cells": {}, "col_widths": {}, "row_heights": {}
                }
            }
        }
        self.banned_users = {}
        self.admins = []
        config_dir = os.path.join(os.path.dirname(os.path.abspath(sys.argv[0])), "Bober Sheet Server Data")
        os.makedirs(config_dir, exist_ok=True)
        self.data_file = os.path.join(config_dir, "server_data.json")
        self.bans_file = os.path.join(config_dir, "bans_data.json")
        self.admins_file = os.path.join(config_dir, "admins_data.json")
        self.settings_file = os.path.join(config_dir, "server_settings.json")

        self.unban_all_btn = None
        
        self.setup_ui()
        self.load_data()
        self.load_bans()
        self.load_admins()
        self.load_settings()
        self.refresh_ban_list()
        
        self.log_signal.connect(self.log_message)
        self.client_connected.connect(self.on_client_connected)
        self.client_disconnected.connect(self.on_client_disconnected)

    def setup_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        layout = QHBoxLayout(central)

        left_panel = QFrame()
        left_layout = QVBoxLayout(left_panel)
        
        self.server_name_input = QLineEdit()
        self.server_name_input.setText("Test Server")
        self.server_name_input.setPlaceholderText("Server Name")
        left_layout.addWidget(QLabel("Server Name:"))
        left_layout.addWidget(self.server_name_input)

        self.ip_input = QLineEdit("0.0.0.0")
        left_layout.addWidget(QLabel("Bind IP:"))
        left_layout.addWidget(self.ip_input)

        self.port_input = QLineEdit("5050")
        left_layout.addWidget(QLabel("Port:"))
        left_layout.addWidget(self.port_input)

        self.key_input = QLineEdit()
        self.key_input.setPlaceholderText("Server Key (Optional)")
        left_layout.addWidget(QLabel("Server Key:"))
        left_layout.addWidget(self.key_input)

        self.start_btn = QPushButton("Start Server")
        self.start_btn.clicked.connect(self.toggle_server)
        left_layout.addWidget(self.start_btn)

        self.user_list_widget = QListWidget()
        self.user_list_widget.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.user_list_widget.customContextMenuRequested.connect(self.show_user_menu)
        left_layout.addWidget(QLabel("Connected Users:"))
        left_layout.addWidget(self.user_list_widget)

        made_by = QLabel('<b><font color="#7B2CBF">Made by Dralder</font>&nbsp;<font color="cyan">V1.0.0</font></b>')
        made_by.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        left_layout.addWidget(made_by)
        layout.addWidget(left_panel, stretch=1)

        right_panel = QFrame()
        right_layout = QVBoxLayout(right_panel)
        
        self.tabs = QTabWidget()
        self.tabs.currentChanged.connect(self.on_tab_changed)
        
        self.log_widget = QListWidget()
        self.tabs.addTab(self.log_widget, "Server Logs")
        
        self.ban_widget = QListWidget()
        self.ban_widget.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.ban_widget.customContextMenuRequested.connect(self.show_ban_menu)
        self.tabs.addTab(self.ban_widget, "Ban List")

        right_layout.addWidget(self.tabs)

        self.unban_all_btn = QPushButton("Unban All")
        self.unban_all_btn.clicked.connect(self.unban_all)
        self.unban_all_btn.setVisible(False)
        right_layout.addWidget(self.unban_all_btn)

        layout.addWidget(right_panel, stretch=2)

    def on_tab_changed(self, index):
        if self.unban_all_btn:
            self.unban_all_btn.setVisible(self.tabs.tabText(index) == "Ban List")

    def load_settings(self):
        if os.path.exists(self.settings_file):
            try:
                with open(self.settings_file, "r") as f:
                    settings = json.load(f)
                    if "geometry" in settings:
                        self.restoreGeometry(QByteArray.fromBase64(settings["geometry"].encode('utf-8')))
            except:
                self.resize(850, 650)
        else:
            self.resize(850, 650)

    def save_settings(self):
        try:
            with open(self.settings_file, "w") as f:
                json.dump({"geometry": self.saveGeometry().toBase64().data().decode('utf-8')}, f)
        except: pass

    def closeEvent(self, event):
        self.save_settings()
        self.stop_server()
        event.accept()

    def load_data(self):
        if os.path.exists(self.data_file):
            try:
                with open(self.data_file, 'r') as f:
                    data = json.load(f)
                    if "sheet_data" in data:
                        self.sheet_data = data["sheet_data"]
            except: pass

    def save_data(self):
        try:
            with open(self.data_file, 'w') as f:
                json.dump({"sheet_data": self.sheet_data}, f)
        except: pass

    def load_bans(self):
        if os.path.exists(self.bans_file):
            try:
                with open(self.bans_file, 'r') as f:
                    self.banned_users = json.load(f)
            except: pass

    def save_bans(self):
        try:
            with open(self.bans_file, 'w') as f:
                json.dump(self.banned_users, f)
        except: pass

    def load_admins(self):
        if os.path.exists(self.admins_file):
            try:
                with open(self.admins_file, 'r') as f:
                    self.admins = json.load(f)
            except: pass

    def save_admins(self):
        try:
            with open(self.admins_file, 'w') as f:
                json.dump(self.admins, f)
        except: pass

    def refresh_ban_list(self):
        self.ban_widget.clear()
        for uid, name in self.banned_users.items():
            item = QListWidgetItem(f"{name} ({uid})")
            item.setData(Qt.ItemDataRole.UserRole, uid)
            self.ban_widget.addItem(item)

    def log_message(self, msg):
        self.log_widget.addItem(msg)
        self.log_widget.scrollToBottom()

    def toggle_server(self):
        if not self.is_running:
            self.start_server()
        else:
            self.stop_server()

    def start_server(self):
        ip = self.ip_input.text().strip()
        port_str = self.port_input.text().strip()
        server_name = self.server_name_input.text().strip()

        if not ip or not port_str or not server_name:
            QMessageBox.warning(self, "Error", "Server Name, Bind IP, and Port cannot be empty.")
            return

        try:
            port = int(port_str)
            self.current_server_key = self.key_input.text()
            self.server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.server_socket.bind((ip, port))
            self.server_socket.listen(10)
            self.is_running = True
            self.start_btn.setText("Stop Server")
            self.start_btn.setStyleSheet("background-color: #BF360C;")
            self.server_name_input.setEnabled(False)
            self.ip_input.setEnabled(False)
            self.port_input.setEnabled(False)
            self.key_input.setEnabled(False)
            
            threading.Thread(target=self.accept_clients, daemon=True).start()
            self.log_signal.emit(f"Server started on {ip}:{port}")
        except Exception as e:
            QMessageBox.critical(self, "Error", str(e))

    def stop_server(self):
        self.is_running = False
        if self.server_socket:
            self.server_socket.close()
        for client_sock in list(self.clients.keys()):
            client_sock.close()
        self.clients.clear()
        self.user_list_widget.clear()
        self.start_btn.setText("Start Server")
        self.start_btn.setStyleSheet("")
        self.server_name_input.setEnabled(True)
        self.ip_input.setEnabled(True)
        self.port_input.setEnabled(True)
        self.key_input.setEnabled(True)
        self.log_signal.emit("Server stopped")

    def accept_clients(self):
        while self.is_running:
            try:
                client_sock, addr = self.server_socket.accept()
                threading.Thread(target=self.handle_client, args=(client_sock, addr), daemon=True).start()
            except:
                break

    def read_full_message(self, sock, buffer):
        while b'\n<END>\n' not in buffer:
            try:
                chunk = sock.recv(8192)
                if not chunk: return None, buffer
                buffer += chunk
            except:
                return None, buffer
        parts = buffer.split(b'\n<END>\n', 1)
        return parts[0].decode('utf-8'), parts[1] if len(parts) > 1 else b""

    def send_to_client(self, client_sock, data_dict):
        try:
            payload = json.dumps(data_dict) + "\n<END>\n"
            client_sock.sendall(payload.encode('utf-8'))
        except:
            pass

    def handle_client(self, client_sock, addr):
        buffer = b""
        try:
            msg, buffer = self.read_full_message(client_sock, buffer)
            if not msg: raise Exception("No auth message")
            
            auth_data = json.loads(msg)
            req_key = auth_data.get("key", "")
            uid = auth_data.get("user_id", "Unknown")
            username = auth_data.get("username", "Anonymous")

            if uid in self.banned_users:
                client_sock.sendall(b"BANNED\n<END>\n")
                client_sock.close()
                return
            
            if self.current_server_key and req_key != self.current_server_key:
                client_sock.sendall(b"INVALID_KEY\n<END>\n")
                client_sock.close()
                return

            client_sock.sendall(b"OK\n<END>\n")
            self.client_connected.emit(client_sock, uid, username)
            
            while self.is_running:
                msg, buffer = self.read_full_message(client_sock, buffer)
                if not msg: break
                
                data = json.loads(msg)
                if data.get("type") == "update_sheets":
                    if self.clients.get(client_sock, {}).get("role") == "Admin":
                        self.sheet_data = data.get("data", self.sheet_data)
                        self.save_data()
                        log_msg = data.get("log", "Updated sheets")
                        self.log_signal.emit(f"[{username}] {log_msg}")
                        self.broadcast({"type": "sheet_data", "data": self.sheet_data})
                elif data.get("type") == "kick_user":
                    if self.clients.get(client_sock, {}).get("role") == "Admin":
                        target_uid = data.get("target_uid")
                        self.kick_user_by_uid(target_uid, username)
                elif data.get("type") == "ban_user":
                    if self.clients.get(client_sock, {}).get("role") == "Admin":
                        target_uid = data.get("target_uid")
                        self.ban_user_by_uid(target_uid, username)

        except Exception as e:
            pass
        finally:
            self.client_disconnected.emit(client_sock)

    def on_client_connected(self, client_sock, uid, username):
        role = "Admin" if uid in self.admins else "User"

        self.clients[client_sock] = {"user_id": uid, "username": username, "role": role}
        
        item = QListWidgetItem(f"{username} ({uid}) [{role}]")
        item.setData(Qt.ItemDataRole.UserRole, client_sock)
        self.user_list_widget.addItem(item)
        
        self.log_signal.emit(f"Client connected: {username} ({uid})")
        
        self.send_to_client(client_sock, {"type": "server_info", "name": self.server_name_input.text()})
        self.send_to_client(client_sock, {"type": "role_update", "role": role})
        self.send_to_client(client_sock, {"type": "sheet_data", "data": self.sheet_data})
        self.broadcast_user_list()

    def on_client_disconnected(self, client_sock):
        if client_sock in self.clients:
            username = self.clients[client_sock]["username"]
            del self.clients[client_sock]
            self.log_signal.emit(f"Client disconnected: {username}")
            
            for i in range(self.user_list_widget.count()):
                item = self.user_list_widget.item(i)
                if item.data(Qt.ItemDataRole.UserRole) == client_sock:
                    self.user_list_widget.takeItem(i)
                    break
            
            self.broadcast_user_list()
        try: client_sock.close()
        except: pass

    def broadcast(self, data_dict, exclude=None):
        payload = (json.dumps(data_dict) + "\n<END>\n").encode('utf-8')
        for sock in list(self.clients.keys()):
            if sock != exclude:
                try:
                    sock.sendall(payload)
                except:
                    pass

    def broadcast_user_list(self):
        users_info = {info["user_id"]: {"name": info["username"], "role": info["role"]} 
                      for info in self.clients.values()}
        self.broadcast({"type": "user_list", "users": users_info})

    def get_client_sock_by_uid(self, uid):
        for sock, info in self.clients.items():
            if info["user_id"] == uid:
                return sock
        return None

    def kick_user_by_uid(self, uid, by_user):
        if not uid: return
        sock = self.get_client_sock_by_uid(uid)
        if not sock: return
        target_info = self.clients.get(sock)
        if not target_info or target_info.get("role") == "Admin": return
        self.send_to_client(sock, {"type": "KICKED"})
        self.log_signal.emit(f"Kicked user: {target_info['username']} ({uid}) by {by_user}")
        sock.close()

    def ban_user_by_uid(self, uid, by_user):
        if not uid: return
        sock = self.get_client_sock_by_uid(uid)
        if not sock: return
        target_info = self.clients.get(sock)
        if not target_info or target_info.get("role") == "Admin": return
        username = target_info["username"]
        self.send_to_client(sock, {"type": "BANNED"})
        self.banned_users[uid] = username
        self.save_bans()
        self.refresh_ban_list()
        self.log_signal.emit(f"Banned user: {username} ({uid}) by {by_user}")
        sock.close()

    def show_user_menu(self, pos):
        item = self.user_list_widget.itemAt(pos)
        if not item: return
        client_sock = item.data(Qt.ItemDataRole.UserRole)
        if client_sock not in self.clients: return

        menu = QMenu()
        current_role = self.clients[client_sock]["role"]
        new_role = "Admin" if current_role == "User" else "User"
        uid = self.clients[client_sock]["user_id"]
        username = self.clients[client_sock]["username"]
        
        toggle_action = menu.addAction(f"Set Role to {new_role}")
        kick_action = menu.addAction("Kick")
        ban_action = menu.addAction("Ban")
        
        action = menu.exec(self.user_list_widget.mapToGlobal(pos))
        
        if action == toggle_action:
            self.clients[client_sock]["role"] = new_role
            if new_role == "Admin":
                if uid not in self.admins:
                    self.admins.append(uid)
            else:
                if uid in self.admins:
                    self.admins.remove(uid)
            self.save_admins()
            
            item.setText(f"{username} ({uid}) [{new_role}]")
            self.send_to_client(client_sock, {"type": "role_update", "role": new_role})
            self.broadcast_user_list()
            self.log_signal.emit(f"Changed role for {username} to {new_role}")
        elif action == kick_action:
            self.send_to_client(client_sock, {"type": "KICKED"})
            self.log_signal.emit(f"Kicked user: {username} ({uid}) by Server")
            client_sock.close()
        elif action == ban_action:
            self.send_to_client(client_sock, {"type": "BANNED"})
            self.banned_users[uid] = username
            self.save_bans()
            self.refresh_ban_list()
            self.log_signal.emit(f"Banned user: {username} ({uid}) by Server")
            client_sock.close()

    def show_ban_menu(self, pos):
        item = self.ban_widget.itemAt(pos)
        if not item: return
        uid = item.data(Qt.ItemDataRole.UserRole)
        
        menu = QMenu()
        unban_action = menu.addAction("Unban User")
        
        action = menu.exec(self.ban_widget.mapToGlobal(pos))
        
        if action == unban_action:
            if uid in self.banned_users:
                username = self.banned_users.pop(uid)
                self.save_bans()
                self.refresh_ban_list()
                self.log_signal.emit(f"Unbanned user: {username} ({uid})")

    def unban_all(self):
        if not self.banned_users: return
        self.banned_users.clear()
        self.save_bans()
        self.refresh_ban_list()
        self.log_signal.emit("Unbanned all users")

if __name__ == '__main__':
    set_app_id()
    app = QApplication(sys.argv)
    app.setApplicationName("Bober Sheet Server")
    app.setApplicationDisplayName("Bober Sheet Server")
    app.setWindowIcon(QIcon(resource_path("server.ico")))
    window = ServerApp()
    window.setWindowIcon(QIcon(resource_path("server.ico")))
    window.show()
    sys.exit(app.exec())
