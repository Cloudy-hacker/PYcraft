# -*- coding: utf-8 -*-
import pygame, sys, threading, random, math
from constants import *
from items import Item
from sprites import Sprites
from network import discover_servers
from entities import Zombie

class MainMenu:
    def __init__(self, game):
        self.game = game
        self.nickname = "Player"
        self.input_active = False
        self.menu_state = "main"
        self.buttons = {}
        self.ip_input = "127.0.0.1"
        self.ip_input_active = False
        self.discovered_servers = []
        self.status_message = ""
        self.status_timer = 0
        # экран создания мира
        self.selected_slot = 0
        self.editing = False          # режим изменения существующего мира
        self.editing_slot = 0
        self.world_name_input = "Новый мир"
        self.world_name_active = False
        self.w_mode = "normal"        # normal | peaceful
        self.w_creative = False
        self.w_type = "normal"        # normal | flat
        self.w_size = 100             # 100 | 1500
        self._load_nickname()

    NICK_FILE = "nickname.txt"

    def _load_nickname(self):
        try:
            with open(self.NICK_FILE, 'r', encoding='utf-8') as f:
                nick = f.read().strip()
            if nick:
                self.nickname = nick[:20]
        except OSError:
            pass

    def save_nickname(self):
        """Запомнить никнейм для следующих запусков"""
        try:
            with open(self.NICK_FILE, 'w', encoding='utf-8') as f:
                f.write(self.nickname)
        except OSError:
            pass

    def _slot_meta(self, slot):
        """Короткие данные о мире в слоте или None, если слот пустой"""
        import os, json
        path = "world_save_slot{}.json".format(slot)
        if not os.path.exists(path):
            return None
        try:
            with open(path, 'r', encoding='utf-8') as f:
                data = json.load(f)
        except Exception:
            return None
        return {
            "name": data.get("name", "Мир"),
            "type": "Плоский" if data.get("world_type") == "flat" else "Обычный",
            "mode": "Мирный" if data.get("mode") == "peaceful" else "Обычный",
            "creative": bool(data.get("creative", False)),
            "size": data.get("size", 100),
        }

    def _copy_world(self, slot):
        """Копия мира: сейвы слота переносятся в первый свободный слот"""
        import os, shutil
        target = None
        for j in range(1, 6):
            if not os.path.exists("world_save_slot{}.json".format(j)):
                target = j
                break
        if target is None:
            self.show_status("Нет свободных слотов для копии")
            return
        for base in ("world_save", "player_save", "drops_save"):
            src = "{}_slot{}.json".format(base, slot)
            if os.path.exists(src):
                shutil.copy(src, "{}_slot{}.json".format(base, target))
        self.show_status("Мир скопирован в слот {}".format(target))

    def _save_slot_meta(self, slot):
        """Сохранить изменённые настройки (имя, режим) в сейв слота"""
        import json
        path = "world_save_slot{}.json".format(slot)
        try:
            with open(path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            data["name"] = self.world_name_input.strip() or data.get("name", "Мир")
            data["mode"] = self.w_mode
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False)
            self.show_status("Настройки мира сохранены")
        except Exception as e:
            self.show_status("Ошибка сохранения: {}".format(e))

    def _icon_pencil(self, rect):
        """Иконка карандаша примитивами (без внешних картинок)"""
        pygame.draw.line(self.game.screen, C_TEXT,
                         (rect.x + 7, rect.y + rect.h - 7), (rect.x + rect.w - 7, rect.y + 7), 2)
        pygame.draw.line(self.game.screen, C_TEXT,
                         (rect.x + 7, rect.y + rect.h - 7), (rect.x + 11, rect.y + rect.h - 11), 2)

    def _icon_copy(self, rect):
        """Иконка копии: два прямоугольника"""
        pygame.draw.rect(self.game.screen, C_TEXT, (rect.x + 6, rect.y + 6, 14, 14), 1)
        pygame.draw.rect(self.game.screen, C_TEXT, (rect.x + 11, rect.y + 11, 14, 14), 1)

    def _icon_cross(self, rect):
        """Иконка крестика"""
        pygame.draw.line(self.game.screen, (255, 80, 80),
                         (rect.x + 8, rect.y + 8), (rect.x + rect.w - 8, rect.y + rect.h - 8), 2)
        pygame.draw.line(self.game.screen, (255, 80, 80),
                         (rect.x + rect.w - 8, rect.y + 8), (rect.x + 8, rect.y + rect.h - 8), 2)

    def _draw_world_preview(self):
        """Затемнённая визуализация выбранного типа мира как фон меню:
        плоский — только трава, обычный — трава с деревьями, камнями и ягодами."""
        g = self.game
        tree_p = 0.08 if self.w_type == "normal" else 0.0
        for ty in range(H // TILE + 1):
            for tx in range(W // TILE + 1):
                h = ((tx * 73856093) ^ (ty * 19349663) ^ 12345) & 0x7FFFFFFF
                v = h % 100
                color = C_BG_DARK if v < 30 else (C_BG_LIGHT if v < 50 else C_BG)
                pygame.draw.rect(g.screen, color, (tx * TILE, ty * TILE, TILE, TILE))
                if self.w_type != "normal":
                    continue
                r = (h // 100) % 100 / 100.0
                if r < tree_p:
                    g.screen.blit(g.sprites.tree, (tx * TILE, ty * TILE))
                elif r < 0.11:
                    g.screen.blit(g.sprites.stone, (tx * TILE, ty * TILE))
                elif r < 0.12:
                    g.screen.blit(g.sprites.berry, (tx * TILE, ty * TILE))
        overlay = pygame.Surface((W, H), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 150))
        g.screen.blit(overlay, (0, 0))

    def _toggle(self, key, rect, text, on):
        """Кнопка-переключатель: рамка выделена, если вариант выбран"""
        pygame.draw.rect(self.game.screen, C_MENU_BTN, rect)
        if on:
            pygame.draw.rect(self.game.screen, C_SEL, rect, 3)
        bt = self.game.font.render(text, True, C_TEXT)
        self.game.screen.blit(bt, bt.get_rect(center=rect.center))

    def _draw_worlds(self):
        self._draw_worlds_bg("normal")   # список слотов — на фоне обычного мира
        t = self.game.font_big.render("Одиночная игра — выберите мир", True, C_TEXT)
        self.game.screen.blit(t, (W // 2 - t.get_width() // 2, 40))
        self.buttons = {}
        for i in range(5):
            r = pygame.Rect(W // 2 - 220, 100 + i * 72, 440, 60)
            meta = self._slot_meta(i + 1)
            pygame.draw.rect(self.game.screen, C_MENU_BTN, r)
            pygame.draw.rect(self.game.screen, C_MENU_BTN_HOVER, r, 2)
            if meta:
                line = "{}. {}".format(i + 1, meta["name"])
                info = "{} | {} | {}x{}{}".format(
                    meta["type"], meta["mode"], meta["size"], meta["size"],
                    " | Креатив" if meta["creative"] else "")
                color = C_TEXT
                # кнопки действий на карточке: карандаш, копия, крестик
                edit_r = pygame.Rect(r.right - 114, r.y + 14, 32, 32)
                copy_r = pygame.Rect(r.right - 76, r.y + 14, 32, 32)
                del_r = pygame.Rect(r.right - 38, r.y + 14, 32, 32)
                pygame.draw.rect(self.game.screen, C_SLOT, edit_r)
                pygame.draw.rect(self.game.screen, C_SLOT, copy_r)
                pygame.draw.rect(self.game.screen, (90, 50, 50), del_r)
                self._icon_pencil(edit_r)
                self._icon_copy(copy_r)
                self._icon_cross(del_r)
                # ВАЖНО: регистрируем ДО rect слота, чтобы клик по кнопке
                # не попадал внутрь слота (словарь проверяется по порядку)
                self.buttons["edit{}".format(i + 1)] = edit_r
                self.buttons["copy{}".format(i + 1)] = copy_r
                self.buttons["del{}".format(i + 1)] = del_r
            else:
                line = "{}. <пусто>".format(i + 1)
                info = "Создать новый мир"
                color = (170, 170, 170)
            self.game.screen.blit(self.game.font.render(line, True, color), (r.x + 12, r.y + 8))
            self.game.screen.blit(self.game.font_small.render(info, True, (170, 170, 170)), (r.x + 12, r.y + 34))
            self.buttons["slot{}".format(i + 1)] = r
        back = pygame.Rect(W // 2 - 120, 480, 240, 40)
        self._btn(back, "Назад")
        self.buttons["back"] = back

    def _draw_worlds_bg(self, world_type):
        old = self.w_type
        self.w_type = world_type
        self._draw_world_preview()
        self.w_type = old

    def _draw_create(self):
        self._draw_world_preview()
        g = self.game
        cx = W // 2
        if self.editing:
            t = g.font_big.render("Изменение мира (слот {})".format(self.editing_slot), True, C_TEXT)
        else:
            t = g.font_big.render("Создание мира (слот {})".format(self.selected_slot), True, C_TEXT)
        g.screen.blit(t, (cx - t.get_width() // 2, 20))
        # название
        g.screen.blit(g.font.render("Название:", True, C_TEXT), (cx - 220, 70))
        name_box = pygame.Rect(cx - 110, 68, 320, 28)
        pygame.draw.rect(g.screen, C_SLOT, name_box)
        if self.world_name_active:
            pygame.draw.rect(g.screen, C_SEL, name_box, 2)
        g.screen.blit(g.font.render(self.world_name_input, True, C_TEXT), (name_box.x + 5, name_box.y + 5))
        # режим
        g.screen.blit(g.font.render("Режим:", True, C_TEXT), (cx - 220, 118))
        b1 = pygame.Rect(cx - 110, 112, 150, 34)
        b2 = pygame.Rect(cx + 60, 112, 150, 34)
        self._toggle("mode", b1, "Обычный", self.w_mode == "normal")
        self._toggle("mode", b2, "Мирный", self.w_mode == "peaceful")
        if self.editing:
            # при изменении существующего мира: имя и режим, остальное заблокировано
            note = g.font_small.render(
                "Тип, масштаб и режим игры (креатив) у существующего мира изменить нельзя.",
                True, (200, 180, 120))
            g.screen.blit(note, (cx - note.get_width() // 2, 160))
            create = pygame.Rect(cx - 220, 200, 210, 45)
            back = pygame.Rect(cx + 10, 200, 210, 45)
            self._btn(create, "Сохранить")
            self._btn(back, "Назад")
            self.buttons = {
                "name": name_box, "mode_normal": b1, "mode_peaceful": b2,
                "create": create, "back": back,
            }
            return
        b3 = pygame.Rect(cx - 110, 156, 320, 34)
        self._toggle("creative", b3, "Креатив: {}".format("ВКЛ" if self.w_creative else "ВЫКЛ"), self.w_creative)
        # тип мира
        g.screen.blit(g.font.render("Тип мира:", True, C_TEXT), (cx - 220, 212))
        b4 = pygame.Rect(cx - 110, 206, 150, 34)
        b5 = pygame.Rect(cx + 60, 206, 150, 34)
        self._toggle("type", b4, "Обычный", self.w_type == "normal")
        self._toggle("type", b5, "Плоский", self.w_type == "flat")
        # масштаб
        g.screen.blit(g.font.render("Масштаб:", True, C_TEXT), (cx - 220, 262))
        b6 = pygame.Rect(cx - 110, 256, 150, 34)
        b7 = pygame.Rect(cx + 60, 256, 150, 34)
        self._toggle("size", b6, "100 x 100", self.w_size == 100)
        self._toggle("size", b7, "1500 x 1500", self.w_size == 1500)
        hint = g.font_small.render("Фон показывает выбранный тип мира. Мирный — без зомби. "
                                   "Креатив — без урона и голода, блоки не тратятся.", True, (190, 190, 190))
        g.screen.blit(hint, (cx - hint.get_width() // 2, 306))
        create = pygame.Rect(cx - 220, 340, 210, 45)
        back = pygame.Rect(cx + 10, 340, 210, 45)
        self._btn(create, "Создать мир")
        self._btn(back, "Назад")
        self.buttons = {
            "name": name_box, "mode_normal": b1, "mode_peaceful": b2, "creative": b3,
            "type_normal": b4, "type_flat": b5, "size_100": b6, "size_1500": b7,
            "create": create, "back": back,
        }
    
    def draw(self):
        if self.menu_state in ("worlds", "create"):
            # фон рисуют сами экраны (превью мира + затемнение)
            if self.menu_state == "worlds": self._draw_worlds()
            else: self._draw_create()
        else:
            self.game.screen.fill(C_MENU_BG)
            if self.menu_state == "main": self._draw_main()
            elif self.menu_state == "multiplayer": self._draw_multi()
            elif self.menu_state == "join": self._draw_join()
        if self.status_timer > 0:
            self.status_timer -= 1/30
            s = self.game.font.render(self.status_message, True, (255,200,100))
            self.game.screen.blit(s, (W//2-s.get_width()//2, H-50))
        pygame.display.flip()
    
    def _draw_main(self):
        t = self.game.font_big.render("PYcraft 2.1", True, C_TEXT)
        self.game.screen.blit(t, (W//2-t.get_width()//2, 80))
        sub = self.game.font.render("Barberry Client", True, (150,150,150))
        self.game.screen.blit(sub, (W//2-sub.get_width()//2, 110))
        nick_label = self.game.font.render("Никнейм:", True, C_TEXT)
        self.game.screen.blit(nick_label, (W//2-200, 160))
        nick_box = pygame.Rect(W//2-100, 160, 200, 30)
        pygame.draw.rect(self.game.screen, C_SLOT, nick_box)
        if self.input_active:
            pygame.draw.rect(self.game.screen, C_SEL, nick_box, 2)
        self.game.screen.blit(self.game.font.render(self.nickname, True, C_TEXT), (nick_box.x+5, nick_box.y+5))
        single = pygame.Rect(W//2-120, 230, 240, 45)
        multi = pygame.Rect(W//2-120, 290, 240, 45)
        quit_btn = pygame.Rect(W//2-120, 350, 240, 45)
        self._btn(single, "Одиночная игра")
        self._btn(multi, "Мультиплеер")
        self._btn(quit_btn, "Выход")
        self.buttons = {"single":single,"multi":multi,"quit":quit_btn,"nick":nick_box}
    
    def _draw_multi(self):
        t = self.game.font_big.render("Мультиплеер", True, C_TEXT)
        self.game.screen.blit(t, (W//2-t.get_width()//2, 60))
        create = pygame.Rect(W//2-120, 130, 240, 45)
        join = pygame.Rect(W//2-120, 190, 240, 45)
        back = pygame.Rect(W//2-120, 450, 240, 45)
        self._btn(create, "Создать мир (хост)")
        self._btn(join, "Подключиться")
        self._btn(back, "Назад")
        lt = self.game.font.render("Серверы в локальной сети:", True, C_TEXT)
        self.game.screen.blit(lt, (W//2-120, 260))
        if not self.discovered_servers:
            ns = self.game.font_small.render("Поиск...", True, (150,150,150))
            self.game.screen.blit(ns, (W//2-120, 290))
        else:
            for i,srv in enumerate(self.discovered_servers[:5]):
                st = self.game.font.render(srv['info'], True, C_TEXT)
                ip = self.game.font_small.render(srv['ip'], True, (150,150,150))
                y = 290+i*35
                self.game.screen.blit(st, (W//2-120, y))
                self.game.screen.blit(ip, (W//2-120, y+18))
        self.buttons = {"create":create,"join":join,"back":back}
    
    def _draw_join(self):
        t = self.game.font_big.render("Подключиться", True, C_TEXT)
        self.game.screen.blit(t, (W//2-t.get_width()//2, 60))
        ip_label = self.game.font.render("IP сервера:", True, C_TEXT)
        self.game.screen.blit(ip_label, (W//2-200, 140))
        ip_box = pygame.Rect(W//2-100, 140, 200, 30)
        pygame.draw.rect(self.game.screen, C_SLOT, ip_box)
        if self.ip_input_active:
            pygame.draw.rect(self.game.screen, C_SEL, ip_box, 2)
        self.game.screen.blit(self.game.font.render(self.ip_input, True, C_TEXT), (ip_box.x+5, ip_box.y+5))
        connect = pygame.Rect(W//2-120, 200, 240, 45)
        back = pygame.Rect(W//2-120, 450, 240, 45)
        self._btn(connect, "Подключиться")
        self._btn(back, "Назад")
        self.buttons = {"connect":connect,"back":back,"ip":ip_box}
    
    def _btn(self, rect, text):
        pygame.draw.rect(self.game.screen, C_MENU_BTN, rect)
        pygame.draw.rect(self.game.screen, C_MENU_BTN_HOVER, rect, 2)
        bt = self.game.font.render(text, True, C_TEXT)
        self.game.screen.blit(bt, bt.get_rect(center=rect.center))
    
    def show_status(self, msg):
        self.status_message = msg
        self.status_timer = 3.0
    
    def handle_event(self, event):
        if self.menu_state == "worlds" or self.menu_state == "create":
            self._handle_world_event(event)
            return
        if event.type == pygame.KEYDOWN:
            if self.input_active:
                if event.key == pygame.K_RETURN: self.input_active = False
                elif event.key == pygame.K_BACKSPACE: self.nickname = self.nickname[:-1]
                elif len(self.nickname)<20: self.nickname += event.unicode
            elif self.ip_input_active:
                if event.key == pygame.K_RETURN: self.ip_input_active = False
                elif event.key == pygame.K_BACKSPACE: self.ip_input = self.ip_input[:-1]
                else: self.ip_input += event.unicode
        if event.type == pygame.MOUSEBUTTONDOWN:
            for key,rect in self.buttons.items():
                if rect.collidepoint(event.pos):
                    if key=="single":
                        self.save_nickname()
                        self.menu_state = "worlds"
                    elif key=="multi":
                        self.save_nickname()
                        self.menu_state = "multiplayer"
                        self.discovered_servers = []
                        threading.Thread(target=self._discover, daemon=True).start()
                    elif key=="quit": pygame.quit(); sys.exit()
                    elif key=="nick": self.input_active = True; self.ip_input_active = False
                    elif key=="create":
                        self.show_status("Запуск хоста...")
                        self.game.start_host(self.nickname)
                    elif key=="join": self.menu_state = "join"
                    elif key=="back": self.menu_state = "main"
                    elif key=="connect":
                        self.show_status("Подключение к {}...".format(self.ip_input))
                        self.game.start_client(self.nickname, self.ip_input)
                    elif key=="ip": self.ip_input_active = True
    
    def _handle_world_event(self, event):
        """События экранов 'выбор слота' и 'создание мира'"""
        g = self.game
        if event.type == pygame.KEYDOWN and self.menu_state == "create" and self.world_name_active:
            if event.key == pygame.K_RETURN:
                self.world_name_active = False
            elif event.key == pygame.K_BACKSPACE:
                self.world_name_input = self.world_name_input[:-1]
            elif len(self.world_name_input) < 24 and event.unicode.isprintable():
                self.world_name_input += event.unicode
            return
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            if self.menu_state == "create":
                self.menu_state = "worlds"
                self.editing = False
                self.world_name_active = False
            else:
                self.menu_state = "main"
            return
        if event.type != pygame.MOUSEBUTTONDOWN or event.button != 1:
            return
        for key, rect in self.buttons.items():
            if not rect.collidepoint(event.pos):
                continue
            # кнопки на карточке слота — проверяются раньше самого слота
            if key.startswith("edit"):
                slot = int(key[4:])
                meta = self._slot_meta(slot)
                self.editing = True
                self.editing_slot = slot
                self.world_name_input = meta["name"]
                self.w_mode = "peaceful" if meta["mode"] == "Мирный" else "normal"
                # фон показывает тип изменяемого мира
                self.w_type = "flat" if meta["type"] == "Плоский" else "normal"
                self.w_size = meta["size"]
                self.menu_state = "create"
            elif key.startswith("copy"):
                self._copy_world(int(key[4]))
            elif key.startswith("del"):
                slot = int(key[3:])
                g._delete_slot_saves(slot)
                self.show_status("Мир в слоте {} удалён".format(slot))
            elif key.startswith("slot"):
                slot = int(key[4:])
                self.selected_slot = slot
                meta = self._slot_meta(slot)
                if meta:
                    self.editing = False
                    # слот занят — продолжаем существующий мир с его настройками
                    g.start_singleplayer(self.nickname, slot=slot, config={
                        "name": meta["name"],
                        "world_type": "flat" if meta["type"] == "Плоский" else "normal",
                        "mode": "peaceful" if meta["mode"] == "Мирный" else "normal",
                        "creative": meta["creative"],
                        "size": meta["size"],
                    })
                else:
                    self.world_name_input = "Мир {}".format(slot)
                    self.menu_state = "create"
            elif key == "back":
                if self.menu_state == "create" and self.editing:
                    self.editing = False
                    self.menu_state = "worlds"
                else:
                    self.menu_state = "main" if self.menu_state == "worlds" else "worlds"
            elif key == "name":
                self.world_name_active = True
            elif key == "mode_normal": self.w_mode = "normal"
            elif key == "mode_peaceful": self.w_mode = "peaceful"
            elif key == "creative": self.w_creative = not self.w_creative
            elif key == "type_normal": self.w_type = "normal"
            elif key == "type_flat": self.w_type = "flat"
            elif key == "size_100": self.w_size = 100
            elif key == "size_1500": self.w_size = 1500
            elif key == "create":
                if self.editing:
                    # сохранить имя/режим в сейв существующего мира
                    self._save_slot_meta(self.editing_slot)
                    self.editing = False
                    self.menu_state = "worlds"
                else:
                    g.start_singleplayer(self.nickname, slot=self.selected_slot, config={
                        "name": self.world_name_input.strip() or "Мир {}".format(self.selected_slot),
                        "world_type": self.w_type,
                        "mode": self.w_mode,
                        "creative": self.w_creative,
                        "size": self.w_size,
                    })
            return

    def _discover(self):
        self.discovered_servers = discover_servers(timeout=2.0)


class DevMenu:
    def __init__(self, game):
        self.game = game
        self.open = False
        self.items_per_row = 6
        self.slot_size = 50
        self.padding = 5
        self.time_buttons = []
    
    def open_menu(self):
        self.open = True
    
    def close_menu(self):
        self.open = False
    
    def draw(self):
        if not self.open: return
        pygame.draw.rect(self.game.screen, (20, 20, 20, 200), (50, 50, W-100, H-100))
        pygame.draw.rect(self.game.screen, (100, 100, 100), (50, 50, W-100, H-100), 2)
        title = self.game.font.render("Меню разработчика (E - закрыть)", True, C_TEXT)
        self.game.screen.blit(title, (70, 60))
        time_y = 90
        self.time_buttons = []
        time_labels = [("Утро", 0), ("День", 1), ("Вечер", 2), ("Ночь", 3)]
        btn_w, btn_h = 80, 30
        btn_spacing = 10
        for i, (label, phase) in enumerate(time_labels):
            btn_x = 70 + i * (btn_w + btn_spacing)
            rect = pygame.Rect(btn_x, time_y, btn_w, btn_h)
            self.time_buttons.append((rect, "time_{}".format(phase)))
            pygame.draw.rect(self.game.screen, C_SLOT, rect)
            pygame.draw.rect(self.game.screen, C_SEL, rect, 2)
            text = self.game.font_small.render(label, True, C_TEXT)
            text_rect = text.get_rect(center=rect.center)
            self.game.screen.blit(text, text_rect)
        spawn_btn = pygame.Rect(70, time_y + 40, 160, 30)
        self.time_buttons.append((spawn_btn, "spawn_zombie"))
        pygame.draw.rect(self.game.screen, (150, 50, 50), spawn_btn)
        pygame.draw.rect(self.game.screen, C_SEL, spawn_btn, 2)
        spawn_text = self.game.font_small.render("Зомби рядом (10 блоков)", True, C_TEXT)
        self.game.screen.blit(spawn_text, spawn_text.get_rect(center=spawn_btn.center))
        # режим бога (вместо удалённой команды /god): вкл/выкл одной кнопкой
        god_btn = pygame.Rect(240, time_y + 40, 200, 30)
        self.time_buttons.append((god_btn, "god"))
        pygame.draw.rect(self.game.screen, (200, 170, 40) if self.game.god_mode else C_SLOT, god_btn)
        pygame.draw.rect(self.game.screen, C_SEL, god_btn, 2)
        god_text = self.game.font_small.render(
            "Режим бога: {}".format("ВКЛ" if self.game.god_mode else "ВЫКЛ"), True, C_TEXT)
        self.game.screen.blit(god_text, god_text.get_rect(center=god_btn.center))
        all_items = list(self.game.ALL_ITEMS.items())
        fast_dev_item = Item("Быстрый dev", self.game.sprites.fast_dev, T_FAST_DEV, True)
        all_items.append(("Быстрый dev", fast_dev_item))
        door_item = Item("Дверь", self.game.sprites.door_i, T_DOOR, True)
        all_items.append(("Дверь", door_item))
        x_start = 70
        y_start = 180
        for i, (name, item) in enumerate(all_items):
            row = i // self.items_per_row
            col = i % self.items_per_row
            x = x_start + col * (self.slot_size + self.padding)
            y = y_start + row * (self.slot_size + self.padding)
            pygame.draw.rect(self.game.screen, C_SLOT, (x, y, self.slot_size, self.slot_size))
            pygame.draw.rect(self.game.screen, (90, 90, 90), (x, y, self.slot_size, self.slot_size), 1)
            icon_size = 32
            icon_x = x + (self.slot_size - icon_size) // 2
            icon_y = y + (self.slot_size - icon_size) // 2
            self.game.screen.blit(item.icon, (icon_x, icon_y))
            name_text = self.game.font_small.render(name, True, C_TEXT)
            self.game.screen.blit(name_text, (x + 5, y + self.slot_size - 12))
    
    def handle_click(self, pos):
        if not self.open: return False
        mx, my = pos
        if mx < 50 or mx > W-50 or my < 50 or my > H-50:
            self.close_menu()
            return True
        for rect, action in self.time_buttons:
            if rect.collidepoint(pos):
                if action.startswith("time_"):
                    phase = int(action.split("_")[1])
                    self.game.set_time_phase(phase)
                elif action == "spawn_zombie":
                    self.game.spawn_zombie_nearby()
                elif action == "god":
                    self.game.god_mode = not self.game.god_mode
                    if self.game.god_mode:
                        self.game.hp = 999999
                    self.game.add_chat_message(
                        "Режим бога: {}".format("ВКЛ" if self.game.god_mode else "ВЫКЛ"), (255, 215, 0))
                return True
        all_items = list(self.game.ALL_ITEMS.items())
        fast_dev_item = Item("Быстрый dev", self.game.sprites.fast_dev, T_FAST_DEV, True)
        all_items.append(("Быстрый dev", fast_dev_item))
        door_item = Item("Дверь", self.game.sprites.door_i, T_DOOR, True)
        all_items.append(("Дверь", door_item))
        x_start = 70
        y_start = 180
        for i, (name, item) in enumerate(all_items):
            row = i // self.items_per_row
            col = i % self.items_per_row
            x = x_start + col * (self.slot_size + self.padding)
            y = y_start + row * (self.slot_size + self.padding)
            if x <= mx <= x + self.slot_size and y <= my <= y + self.slot_size:
                self.game._pickup(item, 10)
                return True
        return False


class CommandManager:
    def __init__(self, game):
        self.game = game
        self.commands = {}
        self._register()
    
    def _register(self):
        self.commands["help"] = self.cmd_help
        self.commands["tp"] = self.cmd_tp
        self.commands["heal"] = self.cmd_heal
        self.commands["feed"] = self.cmd_feed
        self.commands["kill"] = self.cmd_kill
        self.commands["give"] = self.cmd_give
        self.commands["clear"] = self.cmd_clear
        self.commands["time"] = self.cmd_time
        self.commands["day"] = lambda a: self.cmd_time(["set","day"])
        self.commands["night"] = lambda a: self.cmd_time(["set","night"])
        self.commands["spawn"] = self.cmd_spawn
        self.commands["say"] = self.cmd_say
        self.commands["stats"] = self.cmd_stats
        self.commands["list"] = self.cmd_list
        self.commands["op"] = self.cmd_op
        self.commands["kick"] = self.cmd_kick
        self.commands["ban"] = self.cmd_ban
        self.commands["unban"] = self.cmd_unban
        self.commands["save"] = self.cmd_save
    
    def execute(self, cmd_str, role="guest"):
        if not cmd_str.startswith("/"): return False
        parts = cmd_str[1:].strip().split()
        if not parts: return False
        cmd_name = parts[0].lower()
        args = parts[1:]
        if cmd_name not in self.commands:
            self.game.add_chat_message("Неизвестная команда: /{}".format(cmd_name), (255,100,100))
            return False
        server_cmds = ["op","kick","ban","unban"]
        if cmd_name in server_cmds and role != "op":
            self.game.add_chat_message("У вас нет прав!", (255,100,100))
            return False
        try:
            self.commands[cmd_name](args)
            return True
        except Exception as e:
            self.game.add_chat_message("Ошибка: {}".format(e), (255,100,100))
            return False
    
    def cmd_help(self, args):
        self.game.add_chat_message("Доступные команды:", (100,255,100))
        for cmd in sorted(self.commands.keys()):
            self.game.add_chat_message("  /{}".format(cmd), (200,200,200))
    
    def cmd_tp(self, args):
        if len(args)<2:
            self.game.add_chat_message("/tp <x> <y>", (255,200,100)); return
        try:
            self.game.px = float(args[0]); self.game.py = float(args[1])
            self.game.add_chat_message("Телепортация: ({:.0f}, {:.0f})".format(self.game.px, self.game.py), (100,255,100))
        except:
            self.game.add_chat_message("Неверные координаты!", (255,100,100))
    
    def cmd_heal(self, args):
        self.game.hp = 100
        self.game.add_chat_message("HP восстановлено!", (100,255,100))
    
    def cmd_feed(self, args):
        self.game.hunger = 100
        self.game.add_chat_message("Голод восстановлен!", (100,255,100))
    
    def cmd_kill(self, args):
        self.game.hp = 0
        self.game.add_chat_message("Вы умерли!", (255,100,100))
    
    def cmd_give(self, args):
        if len(args)<1:
            self.game.add_chat_message("/give <item> [count]", (255,200,100)); return
        name = args[0]; count = int(args[1]) if len(args)>1 else 1
        if name in self.game.ALL_ITEMS:
            self.game._pickup(self.game.ALL_ITEMS[name], count)
            self.game.add_chat_message("Выдано: {} x{}".format(name, count), (100,255,100))
        else:
            self.game.add_chat_message("Неизвестный предмет: {}".format(name), (255,100,100))
    
    def cmd_clear(self, args):
        for s in self.game.hotbar+self.game.inventory:
            s.item=None; s.count=0
        self.game.add_chat_message("Инвентарь очищен!", (100,255,100))
    
    def cmd_time(self, args):
        if len(args)<2 or args[0]!="set":
            self.game.add_chat_message("/time set <day|night>", (255,200,100)); return
        phases = {"day":1,"night":3}
        if args[1] in phases:
            self.game.day_timer = phases[args[1]]*PHASE_LENGTH
            self.game.add_chat_message("Время: {}".format(args[1]), (100,255,100))
    
    def cmd_spawn(self, args):
        angle = random.uniform(0, math.pi*2)
        dist = 10*TILE
        x = self.game.px + math.cos(angle)*dist
        y = self.game.py + math.sin(angle)*dist
        self.game.zombies.append(Zombie(x,y))
        self.game.add_chat_message("Зомби заспавнен!", (100,255,100))
    
    def cmd_say(self, args):
        self.game.add_chat_message("[Сервер] {}".format(' '.join(args)), (255,255,100))
    
    def cmd_stats(self, args):
        self.game.add_chat_message("HP: {:.0f}/100".format(self.game.hp), (200,200,200))
        self.game.add_chat_message("Голод: {:.0f}/100".format(self.game.hunger), (200,200,200))
    
    def cmd_list(self, args):
        self.game.add_chat_message("Игроки: {} (вы)".format(self.game.nickname), (200,200,200))
    
    def cmd_op(self, args):
        if not args:
            self.game.add_chat_message("/op <player>", (255,200,100)); return
        self.game.add_chat_message("{} теперь оператор!".format(args[0]), (255,215,0))
    
    def cmd_kick(self, args):
        if not args:
            self.game.add_chat_message("/kick <player>", (255,200,100)); return
        self.game.add_chat_message("{} кикнут".format(args[0]), (255,100,100))
    
    def cmd_ban(self, args):
        if not args:
            self.game.add_chat_message("/ban <player>", (255,200,100)); return
        self.game.add_chat_message("{} забанен".format(args[0]), (255,100,100))
    
    def cmd_unban(self, args):
        if not args:
            self.game.add_chat_message("/unban <player>", (255,200,100)); return
        self.game.add_chat_message("{} разбанен".format(args[0]), (100,255,100))

    def cmd_save(self, args):
        self.game._save_world()
        self.game.add_chat_message("Мир сохранён вручную!", (100,255,100))
