# -*- coding: utf-8 -*-
"""
Логика мира: генерация, блоки, двери, сохранения
dev-кубы (T_DEV, T_FAST_DEV) — только для роли op
"""
import os, json, random, math, logging
from constants import *
from items import Item, DroppedItem
from entities import Zombie

logger = logging.getLogger(__name__)


class GrassMap:
    """
    Трава, вычисляемая на лету по координатам. Для карт до 1500x1500 хранить
    словарь из 2.25 млн цветов слишком дорого. Детерминирована: одна и та же
    клетка всегда одного цвета при том же сиде (grass_seed сохраняется в сейв).
    """
    def __init__(self, seed=0):
        self.seed = seed & 0xFFFF

    def get(self, key, default=None):
        tx, ty = key
        h = ((tx * 73856093) ^ (ty * 19349663) ^ (self.seed * 83492791)) & 0x7FFFFFFF
        v = h % 100
        if v < 30:
            return C_BG_DARK
        if v < 50:
            return C_BG_LIGHT
        return C_BG


class WorldLogic:
    def _generate_world(self, world_type="normal", size=None):
        """Генерация нового мира. world_type: 'normal' (деревья/камни/ягоды)
        или 'flat' (только трава). size — сторона карты в тайлах."""
        size = int(size or 100)
        self.map_w = self.map_h = size
        self.grass_seed = random.randrange(2 ** 16)
        self.grass = GrassMap(self.grass_seed)
        self.world = {}
        self.doors = {}
        self.dropped_items = []
        self.zombies = []
        if world_type != "flat":
            for ty in range(self.map_h):
                for tx in range(self.map_w):
                    r = random.random()
                    if r < 0.08:
                        self.world[(tx, ty)] = T_TREE
                    elif r < 0.11:
                        self.world[(tx, ty)] = T_STONE
                    elif r < 0.12:
                        self.world[(tx, ty)] = T_BERRY
        cx, cy = self.map_w // 2, self.map_h // 2
        for dy in range(-3, 4):
            for dx in range(-3, 4):
                self.world.pop((cx + dx, cy + dy), None)
        # dev-кубы при создании мира НЕ ставятся — их даёт только чит-код d d b u g g
        self.px = cx * TILE + TILE // 2
        self.py = cy * TILE + TILE // 2

    def spawn_dev_cubes(self):
        """Чит-код: поставить dev-кубы на месте спавна (по бокам от центра)"""
        cx, cy = self.map_w // 2, self.map_h // 2
        added = 0
        for key in ((cx - 2, cy), (cx + 2, cy)):
            if key not in self.world:
                self.world[key] = T_DEV
                added += 1
        if added:
            self.add_chat_message("Dev-кубы появились на месте спавна", (255, 100, 255))
        return added

    def _generate_grass_only(self):
        """Трава без ландшафта (для client-режима, мир приходит с сервера)"""
        self.grass_seed = getattr(self, "grass_seed", 0) or random.randrange(2 ** 16)
        self.grass = GrassMap(self.grass_seed)

    def _slot_suffix(self):
        """Суффикс файлов сейва: слоты миров 1..5, старые сейвы — без суффикса"""
        slot = getattr(self, "world_slot", None)
        return "" if slot is None else "_slot{}".format(slot)

    def _save_world(self):
        try:
            sfx = self._slot_suffix()
            world_data = {
                "name": getattr(self, "world_name", "Мир"),
                "world_type": getattr(self, "world_type", "normal"),
                "mode": "peaceful" if getattr(self, "peaceful", False) else "normal",
                "creative": bool(getattr(self, "creative", False)),
                "size": self.map_w,
                "grass_seed": getattr(self, "grass_seed", 0),
                "tiles": {"{},{}".format(k[0], k[1]): v for k, v in self.world.items()},
                "doors": {"{},{}".format(k[0], k[1]): v for k, v in self.doors.items()},
            }
            with open("world_save{}.json".format(sfx), 'w', encoding='utf-8') as f:
                json.dump(world_data, f, ensure_ascii=False)
            player_data = {
                "px": self.px, "py": self.py,
                "hp": self.hp, "hunger": self.hunger,
                "hotbar": [(s.item.name if s.item else None, s.count) for s in self.hotbar],
                "inventory": [(s.item.name if s.item else None, s.count) for s in self.inventory],
                "sel": self.sel,
                "day_timer": self.day_timer
            }
            with open("player_save{}.json".format(sfx), 'w', encoding='utf-8') as f:
                json.dump(player_data, f, ensure_ascii=False)
            drops_data = [
                {"x": d.x, "y": d.y, "item": d.item.name, "count": d.count}
                for d in self.dropped_items
            ]
            with open("drops_save{}.json".format(sfx), 'w', encoding='utf-8') as f:
                json.dump(drops_data, f, ensure_ascii=False)
            logger.info("Мир сохранён!")
        except Exception as e:
            logger.error("Ошибка сохранения: {}".format(e))

    def _load_world(self):
        """Загрузка мира из слота. Возвращает True, если сейв был загружен."""
        sfx = self._slot_suffix()
        if not os.path.exists("world_save{}.json".format(sfx)):
            logger.info("Сохранение не найдено")
            return False
        try:
            with open("world_save{}.json".format(sfx), 'r', encoding='utf-8') as f:
                world_data = json.load(f)
            self.world_name = world_data.get("name", "Мир")
            self.world_type = world_data.get("world_type", "normal")
            self.peaceful = world_data.get("mode") == "peaceful"
            self.creative = bool(world_data.get("creative", False))
            self.map_w = self.map_h = int(world_data.get("size", self.map_w))
            self.grass_seed = int(world_data.get("grass_seed", 0))
            self.grass = GrassMap(self.grass_seed)
            self.world = {}
            for k, v in world_data.get("tiles", {}).items():
                tx, ty = map(int, k.split(","))
                self.world[(tx, ty)] = v
            self.doors = {}
            for k, v in world_data.get("doors", {}).items():
                tx, ty = map(int, k.split(","))
                self.doors[(tx, ty)] = v
            # старые сейвы хранили траву словарём — теперь она вычисляется, игнорируем
            logger.info("Мир загружен! Тайлов: {}, карта {}x{}".format(
                len(self.world), self.map_w, self.map_h))
            if os.path.exists("player_save{}.json".format(sfx)):
                with open("player_save{}.json".format(sfx), 'r', encoding='utf-8') as f:
                    player_data = json.load(f)
                self.px = player_data.get("px", self.px)
                self.py = player_data.get("py", self.py)
                self.hp = player_data.get("hp", 100)
                self.hunger = player_data.get("hunger", 100)
                self.sel = player_data.get("sel", 0)
                self.day_timer = player_data.get("day_timer", 0)
                for i, (item_name, count) in enumerate(player_data.get("hotbar", [])):
                    if i < len(self.hotbar) and item_name and item_name in self.ALL_ITEMS:
                        self.hotbar[i].item = self.ALL_ITEMS[item_name]
                        self.hotbar[i].count = count
                for i, (item_name, count) in enumerate(player_data.get("inventory", [])):
                    if i < len(self.inventory) and item_name and item_name in self.ALL_ITEMS:
                        self.inventory[i].item = self.ALL_ITEMS[item_name]
                        self.inventory[i].count = count
                logger.info("Игрок загружен!")
            if os.path.exists("drops_save{}.json".format(sfx)):
                with open("drops_save{}.json".format(sfx), 'r', encoding='utf-8') as f:
                    drops_data = json.load(f)
                self.dropped_items = []
                for d in drops_data:
                    if d["item"] in self.ALL_ITEMS:
                        item = self.ALL_ITEMS[d["item"]]
                        self.dropped_items.append(DroppedItem(d["x"], d["y"], item, d["count"]))
                logger.info("Загружено {} выпавших предметов".format(len(self.dropped_items)))
            return True
        except Exception as e:
            logger.error("Ошибка загрузки: {}".format(e))
            return False

    def _delete_slot_saves(self, slot):
        """Удалить файлы сейва слота (кнопка 'Удалить мир')"""
        for base in ("world_save", "player_save", "drops_save"):
            path = "{}_slot{}.json".format(base, slot)
            if os.path.exists(path):
                try:
                    os.remove(path)
                except OSError:
                    pass

    def _tile_under(self, pos):
        wx = pos[0] + self.cam_x
        wy = pos[1] + self.cam_y
        return int(wx // TILE), int(wy // TILE)

    def mine(self, pos):
        if self.map_mode:
            return
        if not self._check_distance(pos):
            return
        tx, ty = self._tile_under(pos)
        key = (tx, ty)
        block = self.world.get(key, T_EMPTY)
        if block in (T_DEV, T_FAST_DEV) and self.role != "op":
            self.add_chat_message("Dev-кубы может брать только op!", (255, 100, 100))
            return
        # инструменты: топор удваивает добычу дерева, кирка — камня
        held = None if self.hotbar[self.sel].empty() else self.hotbar[self.sel].item.name
        if block == T_TREE:
            self.world.pop(key, None)
            self._pickup(self.ALL_ITEMS["Дерево"], 2 if held == "Топор" else 1)
            self._send_block_update(tx, ty, 0)
        elif block == T_STONE:
            self.world.pop(key, None)
            self._pickup(self.ALL_ITEMS["Камень"], 2 if held == "Кирка" else 1)
            self._send_block_update(tx, ty, 0)
        elif block == T_WALL:
            self.world.pop(key, None)
            self._pickup(self.ALL_ITEMS["Стена"], 1)
            self._send_block_update(tx, ty, 0)
        elif block == T_FOUND:
            self.world.pop(key, None)
            self._pickup(self.ALL_ITEMS["Фундамент"], 1)
            self._send_block_update(tx, ty, 0)
        elif block == T_BERRY:
            self.world.pop(key, None)
            self._pickup(self.ALL_ITEMS["Ягоды"], 1)
            self._send_block_update(tx, ty, 0)
        elif block == T_FAST_DEV:
            self.world.pop(key, None)
            fast_dev_item = Item("Быстрый dev", self.sprites.fast_dev, T_FAST_DEV, True)
            self._pickup(fast_dev_item, 1)
            self._send_block_update(tx, ty, 0)
        elif block == T_DEV:
            # куб разработчика НЕ ломаем (раньше он исчезал навсегда без выдачи
            # предмета). Его назначение — открыть dev-меню по ПКМ.
            self.add_chat_message("Куб разработчика: используйте ПКМ, чтобы открыть меню", (255, 255, 100))
        elif block == T_DOOR:
            self.world.pop(key, None)
            self.doors.pop(key, None)
            self._pickup(self.ALL_ITEMS["Дверь"], 1)
            self._send_block_update(tx, ty, 0)

    def place(self, pos):
        if self.map_mode:
            return
        if not self._check_distance(pos):
            return
        slot = self.hotbar[self.sel]
        if slot.empty() or not slot.item.is_block:
            return
        if slot.item.block_type in (T_DEV, T_FAST_DEV) and self.role != "op":
            return
        tx, ty = self._tile_under(pos)
        key = (tx, ty)
        if tx < 0 or tx >= self.map_w or ty < 0 or ty >= self.map_h:
            return
        if key in self.world:
            return
        ptx = int(self.px) // TILE
        pty = int(self.py) // TILE
        if tx == ptx and ty == pty:
            return
        block_type = slot.item.block_type
        self.world[key] = block_type
        if block_type == T_DOOR:
            self.doors[key] = True
        if not self.creative:   # в креативе блоки не расходуются
            slot.take(1)
        self._send_block_update(tx, ty, block_type)

    def _interact_door(self, pos):
        tx, ty = self._tile_under(pos)
        key = (tx, ty)
        if self.world.get(key) == T_DOOR:
            self.doors[key] = not self.doors.get(key, True)
            self._send_door_update(tx, ty, self.doors[key])
            return True
        return False

    def _interact_dev(self, pos):
        if self.role != "op":
            return False
        tx, ty = self._tile_under(pos)
        key = (tx, ty)
        block = self.world.get(key, T_EMPTY)
        if block in (T_DEV, T_FAST_DEV):
            self.dev_menu.open_menu()
            return True
        return False

    def spawn_zombie_nearby(self):
        angle = random.uniform(0, math.pi * 2)
        dist = 10 * TILE
        x = self.px + math.cos(angle) * dist
        y = self.py + math.sin(angle) * dist
        x = max(TILE, min(self.map_w * TILE - TILE, x))
        y = max(TILE, min(self.map_h * TILE - TILE, y))
        self.zombies.append(Zombie(x, y))
