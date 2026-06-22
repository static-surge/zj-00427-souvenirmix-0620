"""数据加载模块 - 从JSON文件读取景区各类产品数据，处理非法文件"""

import json
import os
from typing import List, Dict, Any, Tuple
from datetime import time
from pathlib import Path

from .models import (
    ProductCategory, VisitorProfile, Season,
    Ticket, CableCar, ShuttleBus, Hotel, Restaurant,
    Performance, Merchandise, Coupon, InventoryItem,
    Visitor, Scenario, TimeSlot, BaseProduct,
    StrategyConfig, ComparisonConfig,
)


class DataLoadError(Exception):
    """数据加载异常"""
    pass


class InvalidFileError(DataLoadError):
    """非法文件异常"""
    pass


class SchemaValidationError(DataLoadError):
    """数据Schema验证异常"""
    pass


def _parse_time(value: str) -> time:
    """解析时间字符串 HH:MM 为 time 对象"""
    try:
        h, m = value.split(":")
        return time(int(h), int(m))
    except (ValueError, AttributeError):
        raise SchemaValidationError(f"无效的时间格式: {value}, 需要 HH:MM 格式")


def _parse_time_slots(data: List[Dict[str, Any]]) -> List[TimeSlot]:
    """解析时间段列表"""
    slots = []
    for item in data:
        day = int(item.get("day", 1))
        start = _parse_time(item["start"])
        end = _parse_time(item["end"])
        if start >= end:
            raise SchemaValidationError(f"无效的时间段: start={start} 必须早于 end={end}")
        slots.append(TimeSlot(day=day, start=start, end=end))
    return slots


def _parse_profiles(values: List[str]) -> List[VisitorProfile]:
    """解析游客画像标签列表"""
    result = []
    for v in values:
        try:
            result.append(VisitorProfile(v))
        except ValueError:
            raise SchemaValidationError(f"无效的游客画像标签: {v}")
    return result


def _parse_categories(values: List[str]) -> List[ProductCategory]:
    """解析产品类别列表"""
    result = []
    for v in values:
        try:
            result.append(ProductCategory(v))
        except ValueError:
            raise SchemaValidationError(f"无效的产品类别: {v}")
    return result


def _validate_required_fields(data: Dict[str, Any], fields: List[str], context: str) -> None:
    """验证必填字段"""
    missing = [f for f in fields if f not in data or data[f] in (None, "", [])]
    if missing:
        raise SchemaValidationError(f"{context} 缺少必填字段: {', '.join(missing)}")


def load_json_file(filepath: str) -> Dict[str, Any]:
    """安全加载JSON文件，处理非法文件"""
    path = Path(filepath)

    if not path.exists():
        raise InvalidFileError(f"文件不存在: {filepath}")

    if not path.is_file():
        raise InvalidFileError(f"不是有效文件: {filepath}")

    if path.suffix.lower() != ".json":
        raise InvalidFileError(f"不是JSON文件: {filepath}, 扩展名应为 .json")

    file_size = path.stat().st_size
    if file_size == 0:
        raise InvalidFileError(f"文件为空: {filepath}")

    if file_size > 50 * 1024 * 1024:
        raise InvalidFileError(f"文件过大: {filepath}, 大小 {file_size/1024/1024:.1f}MB 超过 50MB 限制")

    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except json.JSONDecodeError as e:
        raise InvalidFileError(f"JSON解析错误: {filepath}, 行{e.lineno} 列{e.colno}: {e.msg}")
    except UnicodeDecodeError:
        raise InvalidFileError(f"文件编码错误: {filepath}, 请使用 UTF-8 编码")
    except PermissionError:
        raise InvalidFileError(f"没有读取权限: {filepath}")
    except OSError as e:
        raise InvalidFileError(f"读取文件失败: {filepath}, 错误: {str(e)}")

    if not isinstance(data, dict):
        raise InvalidFileError(f"JSON根节点必须是对象: {filepath}")

    return data


def load_tickets(data: Dict[str, Any]) -> List[Ticket]:
    """加载门票数据"""
    items = data.get("items", [])
    if not isinstance(items, list):
        raise SchemaValidationError("tickets.items 必须是列表")

    result = []
    for i, item in enumerate(items):
        ctx = f"tickets[{i}]"
        _validate_required_fields(item, ["id", "name", "price", "cost"], ctx)
        try:
            entry_start = _parse_time(item["entry_time_start"]) if item.get("entry_time_start") else None
            entry_end = _parse_time(item["entry_time_end"]) if item.get("entry_time_end") else None
            ticket = Ticket(
                id=str(item["id"]),
                name=str(item["name"]),
                category=ProductCategory.TICKET,
                price=float(item["price"]),
                cost=float(item["cost"]),
                tags=list(item.get("tags", [])),
                suitable_profiles=_parse_profiles(item.get("suitable_profiles", [])),
                valid_days=int(item.get("valid_days", 1)),
                entry_time_start=entry_start,
                entry_time_end=entry_end,
                is_peak_only=bool(item.get("is_peak_only", False)),
                is_offpeak_only=bool(item.get("is_offpeak_only", False)),
            )
            result.append(ticket)
        except (ValueError, TypeError) as e:
            raise SchemaValidationError(f"{ctx} 数据类型错误: {str(e)}")
    return result


def load_cable_cars(data: Dict[str, Any]) -> List[CableCar]:
    """加载索道数据"""
    items = data.get("items", [])
    if not isinstance(items, list):
        raise SchemaValidationError("cable_cars.items 必须是列表")

    result = []
    for i, item in enumerate(items):
        ctx = f"cable_cars[{i}]"
        _validate_required_fields(item, ["id", "name", "price", "cost", "route"], ctx)
        try:
            cc = CableCar(
                id=str(item["id"]),
                name=str(item["name"]),
                category=ProductCategory.CABLE_CAR,
                price=float(item["price"]),
                cost=float(item["cost"]),
                tags=list(item.get("tags", [])),
                suitable_profiles=_parse_profiles(item.get("suitable_profiles", [])),
                route=str(item["route"]),
                time_slots=_parse_time_slots(item.get("time_slots", [])),
                direction=str(item.get("direction", "up")),
                one_way=bool(item.get("one_way", True)),
            )
            result.append(cc)
        except (ValueError, TypeError) as e:
            raise SchemaValidationError(f"{ctx} 数据类型错误: {str(e)}")
    return result


def load_shuttle_buses(data: Dict[str, Any]) -> List[ShuttleBus]:
    """加载摆渡车数据"""
    items = data.get("items", [])
    if not isinstance(items, list):
        raise SchemaValidationError("shuttle_buses.items 必须是列表")

    result = []
    for i, item in enumerate(items):
        ctx = f"shuttle_buses[{i}]"
        _validate_required_fields(item, ["id", "name", "price", "cost", "route"], ctx)
        try:
            sb = ShuttleBus(
                id=str(item["id"]),
                name=str(item["name"]),
                category=ProductCategory.SHUTTLE_BUS,
                price=float(item["price"]),
                cost=float(item["cost"]),
                tags=list(item.get("tags", [])),
                suitable_profiles=_parse_profiles(item.get("suitable_profiles", [])),
                route=str(item["route"]),
                time_slots=_parse_time_slots(item.get("time_slots", [])),
                stop_count=int(item.get("stop_count", 0)),
            )
            result.append(sb)
        except (ValueError, TypeError) as e:
            raise SchemaValidationError(f"{ctx} 数据类型错误: {str(e)}")
    return result


def load_hotels(data: Dict[str, Any]) -> List[Hotel]:
    """加载酒店数据"""
    items = data.get("items", [])
    if not isinstance(items, list):
        raise SchemaValidationError("hotels.items 必须是列表")

    result = []
    for i, item in enumerate(items):
        ctx = f"hotels[{i}]"
        _validate_required_fields(item, ["id", "name", "price", "cost"], ctx)
        try:
            h = Hotel(
                id=str(item["id"]),
                name=str(item["name"]),
                category=ProductCategory.HOTEL,
                price=float(item["price"]),
                cost=float(item["cost"]),
                tags=list(item.get("tags", [])),
                suitable_profiles=_parse_profiles(item.get("suitable_profiles", [])),
                check_in_time=_parse_time(item.get("check_in_time", "14:00")),
                check_out_time=_parse_time(item.get("check_out_time", "12:00")),
                capacity=int(item.get("capacity", 2)),
                star_rating=int(item.get("star_rating", 3)),
                meal_included=bool(item.get("meal_included", False)),
            )
            result.append(h)
        except (ValueError, TypeError) as e:
            raise SchemaValidationError(f"{ctx} 数据类型错误: {str(e)}")
    return result


def load_restaurants(data: Dict[str, Any]) -> List[Restaurant]:
    """加载餐饮数据"""
    items = data.get("items", [])
    if not isinstance(items, list):
        raise SchemaValidationError("restaurants.items 必须是列表")

    result = []
    for i, item in enumerate(items):
        ctx = f"restaurants[{i}]"
        _validate_required_fields(item, ["id", "name", "price", "cost", "cuisine_type", "meal_period"], ctx)
        try:
            r = Restaurant(
                id=str(item["id"]),
                name=str(item["name"]),
                category=ProductCategory.RESTAURANT,
                price=float(item["price"]),
                cost=float(item["cost"]),
                tags=list(item.get("tags", [])),
                suitable_profiles=_parse_profiles(item.get("suitable_profiles", [])),
                cuisine_type=str(item["cuisine_type"]),
                meal_period=str(item["meal_period"]),
                seating_time_slots=_parse_time_slots(item.get("seating_time_slots", [])),
                is_buffet=bool(item.get("is_buffet", False)),
            )
            result.append(r)
        except (ValueError, TypeError) as e:
            raise SchemaValidationError(f"{ctx} 数据类型错误: {str(e)}")
    return result


def load_performances(data: Dict[str, Any]) -> List[Performance]:
    """加载演艺数据"""
    items = data.get("items", [])
    if not isinstance(items, list):
        raise SchemaValidationError("performances.items 必须是列表")

    result = []
    for i, item in enumerate(items):
        ctx = f"performances[{i}]"
        _validate_required_fields(item, ["id", "name", "price", "cost", "venue"], ctx)
        try:
            p = Performance(
                id=str(item["id"]),
                name=str(item["name"]),
                category=ProductCategory.PERFORMANCE,
                price=float(item["price"]),
                cost=float(item["cost"]),
                tags=list(item.get("tags", [])),
                suitable_profiles=_parse_profiles(item.get("suitable_profiles", [])),
                venue=str(item["venue"]),
                duration_minutes=int(item.get("duration_minutes", 60)),
                schedule=_parse_time_slots(item.get("schedule", [])),
                language=str(item.get("language", "zh")),
            )
            result.append(p)
        except (ValueError, TypeError) as e:
            raise SchemaValidationError(f"{ctx} 数据类型错误: {str(e)}")
    return result


def load_merchandise(data: Dict[str, Any]) -> List[Merchandise]:
    """加载文创数据"""
    items = data.get("items", [])
    if not isinstance(items, list):
        raise SchemaValidationError("merchandise.items 必须是列表")

    result = []
    for i, item in enumerate(items):
        ctx = f"merchandise[{i}]"
        _validate_required_fields(item, ["id", "name", "price", "cost", "type"], ctx)
        try:
            m = Merchandise(
                id=str(item["id"]),
                name=str(item["name"]),
                category=ProductCategory.MERCHANDISE,
                price=float(item["price"]),
                cost=float(item["cost"]),
                tags=list(item.get("tags", [])),
                suitable_profiles=_parse_profiles(item.get("suitable_profiles", [])),
                type=str(item["type"]),
                weight_grams=int(item.get("weight_grams", 0)),
                is_limited=bool(item.get("is_limited", False)),
            )
            result.append(m)
        except (ValueError, TypeError) as e:
            raise SchemaValidationError(f"{ctx} 数据类型错误: {str(e)}")
    return result


def load_coupons(data: Dict[str, Any]) -> List[Coupon]:
    """加载优惠券数据"""
    items = data.get("items", [])
    if not isinstance(items, list):
        raise SchemaValidationError("coupons.items 必须是列表")

    result = []
    for i, item in enumerate(items):
        ctx = f"coupons[{i}]"
        _validate_required_fields(item, ["id", "name", "price", "cost", "discount_type", "discount_value"], ctx)
        dt = item.get("discount_type")
        if dt not in ("amount", "percent"):
            raise SchemaValidationError(f"{ctx} discount_type 必须是 'amount' 或 'percent'")
        try:
            dv = float(item["discount_value"])
            if dt == "percent" and (dv < 0 or dv > 1):
                raise SchemaValidationError(f"{ctx} percent类型折扣值必须在 0-1 之间")
            if dt == "amount" and dv < 0:
                raise SchemaValidationError(f"{ctx} amount类型折扣值不能为负")
            c = Coupon(
                id=str(item["id"]),
                name=str(item["name"]),
                category=ProductCategory.COUPON,
                price=float(item["price"]),
                cost=float(item["cost"]),
                tags=list(item.get("tags", [])),
                suitable_profiles=_parse_profiles(item.get("suitable_profiles", [])),
                discount_type=dt,
                discount_value=dv,
                min_spend=float(item.get("min_spend", 0)),
                applicable_categories=_parse_categories(item.get("applicable_categories", [])),
                max_usage_count=int(item.get("max_usage_count", 1)),
                stackable=bool(item.get("stackable", False)),
            )
            result.append(c)
        except (ValueError, TypeError) as e:
            raise SchemaValidationError(f"{ctx} 数据类型错误: {str(e)}")
    return result


def load_inventory(data: Dict[str, Any]) -> Dict[str, InventoryItem]:
    """加载库存数据"""
    items = data.get("items", [])
    if not isinstance(items, list):
        raise SchemaValidationError("inventory.items 必须是列表")

    result = {}
    for i, item in enumerate(items):
        ctx = f"inventory[{i}]"
        _validate_required_fields(item, ["product_id", "total"], ctx)
        try:
            total = int(item["total"])
            if total < 0:
                raise SchemaValidationError(f"{ctx} total 不能为负")
            peak_alloc = float(item.get("peak_allocation", 0.5))
            offpeak_alloc = float(item.get("offpeak_allocation", 0.5))
            iv = InventoryItem(
                product_id=str(item["product_id"]),
                total=total,
                reserved=int(item.get("reserved", 0)),
                peak_allocation=peak_alloc,
                offpeak_allocation=offpeak_alloc,
            )
            result[iv.product_id] = iv
        except (ValueError, TypeError) as e:
            raise SchemaValidationError(f"{ctx} 数据类型错误: {str(e)}")
    return result


def load_scenario(filepath: str) -> Scenario:
    """加载场景配置"""
    data = load_json_file(filepath)
    ctx = "scenario"
    _validate_required_fields(data, [
        "name", "description", "visitor", "stay_days",
        "budget_min", "budget_max", "season", "date"
    ], ctx)

    v = data["visitor"]
    _validate_required_fields(v, ["profile", "adults"], "scenario.visitor")

    try:
        visitor = Visitor(
            profile=VisitorProfile(v["profile"]),
            adults=int(v.get("adults", 1)),
            children=int(v.get("children", 0)),
            seniors=int(v.get("seniors", 0)),
            total_people=int(v.get("total_people", 0)),
        )
    except ValueError as e:
        raise SchemaValidationError(f"scenario.visitor 错误: {str(e)}")

    try:
        scenario = Scenario(
            name=str(data["name"]),
            description=str(data["description"]),
            visitor=visitor,
            stay_days=int(data["stay_days"]),
            budget_min=float(data["budget_min"]),
            budget_max=float(data["budget_max"]),
            season=Season(data["season"]),
            date=str(data["date"]),
            preferred_tags=list(data.get("preferred_tags", [])),
            excluded_tags=list(data.get("excluded_tags", [])),
        )
    except ValueError as e:
        raise SchemaValidationError(f"scenario 错误: {str(e)}")

    return scenario


def load_comparison_config(filepath: str) -> ComparisonConfig:
    """加载经营策略对比配置"""
    data = load_json_file(filepath)
    ctx = "comparison_config"
    _validate_required_fields(data, [
        "name", "description", "visitor", "stay_days",
        "budget_min", "budget_max", "date", "strategies"
    ], ctx)

    v = data["visitor"]
    _validate_required_fields(v, ["profile", "adults"], "comparison_config.visitor")
    try:
        visitor = Visitor(
            profile=VisitorProfile(v["profile"]),
            adults=int(v.get("adults", 1)),
            children=int(v.get("children", 0)),
            seniors=int(v.get("seniors", 0)),
            total_people=int(v.get("total_people", 0)),
        )
    except ValueError as e:
        raise SchemaValidationError(f"comparison_config.visitor 错误: {str(e)}")

    raw_strategies = data["strategies"]
    if not isinstance(raw_strategies, list):
        raise SchemaValidationError("comparison_config.strategies 必须是列表")

    strategies: List[StrategyConfig] = []
    for i, s in enumerate(raw_strategies):
        sctx = f"comparison_config.strategies[{i}]"
        _validate_required_fields(s, ["key", "label", "season"], sctx)
        try:
            season = Season(s["season"])
        except ValueError:
            raise SchemaValidationError(f"{sctx} 无效的 season: {s['season']}")

        di = float(s.get("discount_intensity", 0.0))
        if di < 0 or di > 0.5:
            raise SchemaValidationError(f"{sctx} discount_intensity 需在 0-0.5 之间")
        ip = float(s.get("inventory_pressure", 1.0))
        if ip <= 0 or ip > 3:
            raise SchemaValidationError(f"{sctx} inventory_pressure 需在 (0,3] 之间")
        bm = float(s.get("budget_multiplier", 1.0))
        if bm <= 0 or bm > 2:
            raise SchemaValidationError(f"{sctx} budget_multiplier 需在 (0,2] 之间")

        strategies.append(StrategyConfig(
            key=str(s["key"]),
            label=str(s["label"]),
            season=season,
            discount_intensity=di,
            inventory_pressure=ip,
            budget_multiplier=bm,
            description=str(s.get("description", "")),
        ))

    if len(strategies) < 2:
        raise SchemaValidationError("comparison_config.strategies 至少需要 2 个策略进行对比")

    try:
        config = ComparisonConfig(
            name=str(data["name"]),
            description=str(data["description"]),
            visitor=visitor,
            stay_days=int(data["stay_days"]),
            budget_min=float(data["budget_min"]),
            budget_max=float(data["budget_max"]),
            date=str(data["date"]),
            preferred_tags=list(data.get("preferred_tags", [])),
            excluded_tags=list(data.get("excluded_tags", [])),
            strategies=strategies,
        )
    except ValueError as e:
        raise SchemaValidationError(f"comparison_config 错误: {str(e)}")

    return config


class ScenicDataStore:
    """景区数据仓储"""

    def __init__(self, data_dir: str = ""):
        self.data_dir = data_dir
        self.tickets: List[Ticket] = []
        self.cable_cars: List[CableCar] = []
        self.shuttle_buses: List[ShuttleBus] = []
        self.hotels: List[Hotel] = []
        self.restaurants: List[Restaurant] = []
        self.performances: List[Performance] = []
        self.merchandise: List[Merchandise] = []
        self.coupons: List[Coupon] = []
        self.inventory: Dict[str, InventoryItem] = {}

    def _filepath(self, name: str) -> str:
        if self.data_dir:
            return os.path.join(self.data_dir, name)
        return name

    def load_all(self) -> Tuple[List[str], List[str]]:
        """加载所有数据文件，返回 (成功列表, 错误列表)"""
        files = {
            "tickets.json": load_tickets,
            "cable_cars.json": load_cable_cars,
            "shuttle_buses.json": load_shuttle_buses,
            "hotels.json": load_hotels,
            "restaurants.json": load_restaurants,
            "performances.json": load_performances,
            "merchandise.json": load_merchandise,
            "coupons.json": load_coupons,
            "inventory.json": load_inventory,
        }
        successes = []
        errors = []

        for filename, loader in files.items():
            fp = self._filepath(filename)
            try:
                data = load_json_file(fp)
                if filename == "inventory.json":
                    self.inventory = loader(data)
                else:
                    items = loader(data)
                    if filename == "tickets.json":
                        self.tickets = items
                    elif filename == "cable_cars.json":
                        self.cable_cars = items
                    elif filename == "shuttle_buses.json":
                        self.shuttle_buses = items
                    elif filename == "hotels.json":
                        self.hotels = items
                    elif filename == "restaurants.json":
                        self.restaurants = items
                    elif filename == "performances.json":
                        self.performances = items
                    elif filename == "merchandise.json":
                        self.merchandise = items
                    elif filename == "coupons.json":
                        self.coupons = items
                successes.append(filename)
            except DataLoadError as e:
                errors.append(f"{filename}: {str(e)}")

        return successes, errors

    def get_all_products(self) -> List[BaseProduct]:
        """获取所有产品（不含优惠券）"""
        return (self.tickets + self.cable_cars + self.shuttle_buses +
                self.hotels + self.restaurants + self.performances +
                self.merchandise)

    def get_inventory(self, product_id: str) -> InventoryItem:
        """获取产品库存，不存在则创建无限库存"""
        if product_id not in self.inventory:
            self.inventory[product_id] = InventoryItem(
                product_id=product_id,
                total=999999,
                reserved=0,
            )
        return self.inventory[product_id]

    def summary(self) -> Dict[str, int]:
        """数据概览"""
        return {
            "tickets": len(self.tickets),
            "cable_cars": len(self.cable_cars),
            "shuttle_buses": len(self.shuttle_buses),
            "hotels": len(self.hotels),
            "restaurants": len(self.restaurants),
            "performances": len(self.performances),
            "merchandise": len(self.merchandise),
            "coupons": len(self.coupons),
            "inventory_items": len(self.inventory),
        }
