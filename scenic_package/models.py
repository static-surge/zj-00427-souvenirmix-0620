"""数据模型定义 - 景区各类产品、游客画像、套餐、约束等"""

from dataclasses import dataclass, field
from typing import List, Dict, Optional, Tuple
from enum import Enum
from datetime import datetime, time


class ProductCategory(Enum):
    """产品类别"""
    TICKET = "ticket"
    CABLE_CAR = "cable_car"
    SHUTTLE_BUS = "shuttle_bus"
    HOTEL = "hotel"
    RESTAURANT = "restaurant"
    PERFORMANCE = "performance"
    MERCHANDISE = "merchandise"
    COUPON = "coupon"


class VisitorProfile(Enum):
    """游客画像标签"""
    FAMILY = "family"
    COUPLE = "couple"
    SOLO = "solo"
    ELDERLY = "elderly"
    STUDENT = "student"
    PHOTOGRAPHY = "photography"
    CULTURE = "culture"
    ADVENTURE = "adventure"


class Season(Enum):
    """季节/淡旺季"""
    PEAK = "peak"
    OFF_PEAK = "off_peak"
    FLAT = "flat"


@dataclass
class TimeSlot:
    """时间段"""
    day: int
    start: time
    end: time

    def overlaps(self, other: "TimeSlot") -> bool:
        if self.day != other.day:
            return False
        return self.start < other.end and other.start < self.end


@dataclass
class BaseProduct:
    """产品基类"""
    id: str
    name: str
    category: ProductCategory
    price: float
    cost: float
    tags: List[str] = field(default_factory=list)
    suitable_profiles: List[VisitorProfile] = field(default_factory=list)
    min_quantity: int = 1
    max_quantity: int = 1

    @property
    def gross_profit(self) -> float:
        return self.price - self.cost

    @property
    def gross_margin(self) -> float:
        return self.gross_profit / self.price if self.price > 0 else 0.0


@dataclass
class Ticket(BaseProduct):
    """门票"""
    valid_days: int = 1
    entry_time_start: Optional[time] = None
    entry_time_end: Optional[time] = None
    is_peak_only: bool = False
    is_offpeak_only: bool = False


@dataclass
class CableCar(BaseProduct):
    """索道"""
    route: str = ""
    time_slots: List[TimeSlot] = field(default_factory=list)
    direction: str = "up"
    one_way: bool = True


@dataclass
class ShuttleBus(BaseProduct):
    """摆渡车"""
    route: str = ""
    time_slots: List[TimeSlot] = field(default_factory=list)
    stop_count: int = 0


@dataclass
class Hotel(BaseProduct):
    """酒店"""
    check_in_time: time = field(default_factory=lambda: time(14, 0))
    check_out_time: time = field(default_factory=lambda: time(12, 0))
    capacity: int = 2
    star_rating: int = 3
    meal_included: bool = False


@dataclass
class Restaurant(BaseProduct):
    """餐饮"""
    cuisine_type: str = ""
    meal_period: str = ""
    seating_time_slots: List[TimeSlot] = field(default_factory=list)
    is_buffet: bool = False


@dataclass
class Performance(BaseProduct):
    """演艺"""
    venue: str = ""
    duration_minutes: int = 60
    schedule: List[TimeSlot] = field(default_factory=list)
    language: str = "zh"


@dataclass
class Merchandise(BaseProduct):
    """文创商品"""
    type: str = ""
    weight_grams: int = 0
    is_limited: bool = False


@dataclass
class Coupon(BaseProduct):
    """优惠券"""
    discount_type: str = "amount"
    discount_value: float = 0.0
    min_spend: float = 0.0
    applicable_categories: List[ProductCategory] = field(default_factory=list)
    max_usage_count: int = 1
    stackable: bool = False
    coupon_price: float = 0.0

    def __post_init__(self):
        self.coupon_price = self.price


@dataclass
class InventoryItem:
    """库存项"""
    product_id: str
    total: int
    reserved: int = 0
    peak_allocation: float = 0.5
    offpeak_allocation: float = 0.5

    @property
    def available(self) -> int:
        return self.total - self.reserved

    @property
    def peak_available(self) -> int:
        return int(self.total * self.peak_allocation) - self.reserved

    @property
    def offpeak_available(self) -> int:
        return int(self.total * self.offpeak_allocation) - self.reserved

    def reserve(self, quantity: int = 1) -> bool:
        if quantity <= self.available:
            self.reserved += quantity
            return True
        return False

    def release(self, quantity: int = 1) -> None:
        self.reserved = max(0, self.reserved - quantity)


@dataclass
class Visitor:
    """游客画像"""
    profile: VisitorProfile
    adults: int = 1
    children: int = 0
    seniors: int = 0
    total_people: int = 0

    def __post_init__(self):
        if self.total_people == 0:
            self.total_people = self.adults + self.children + self.seniors


@dataclass
class Scenario:
    """场景配置"""
    name: str
    description: str
    visitor: Visitor
    stay_days: int
    budget_min: float
    budget_max: float
    season: Season
    date: str
    preferred_tags: List[str] = field(default_factory=list)
    excluded_tags: List[str] = field(default_factory=list)


@dataclass
class PackageItem:
    """套餐中的项目"""
    product: BaseProduct
    quantity: int = 1
    day_assignment: Optional[int] = None
    applied_coupon: Optional[Coupon] = None
    adult_qty: int = 0
    child_qty: int = 0
    senior_qty: int = 0

    @property
    def quantity_breakdown(self) -> str:
        """数量拆分的可读文本，如 '成人x2+儿童x1'"""
        parts = []
        if self.adult_qty > 0:
            parts.append(f"成人x{self.adult_qty}")
        if self.child_qty > 0:
            parts.append(f"儿童x{self.child_qty}")
        if self.senior_qty > 0:
            parts.append(f"老人x{self.senior_qty}")
        if not parts:
            parts.append(f"共x{self.quantity}")
        return "+".join(parts)

    @property
    def subtotal(self) -> float:
        return self.product.price * self.quantity

    @property
    def discounted_price(self) -> float:
        if self.applied_coupon:
            c = self.applied_coupon
            if c.discount_type == "amount":
                discount = min(c.discount_value, self.subtotal)
                return max(0, self.subtotal - discount)
            elif c.discount_type == "percent":
                return self.subtotal * (1 - c.discount_value)
        return self.subtotal

    @property
    def savings(self) -> float:
        return self.subtotal - self.discounted_price

    @property
    def cost(self) -> float:
        return self.product.cost * self.quantity


@dataclass
class ValidationIssue:
    """验证问题"""
    level: str
    code: str
    message: str
    products: List[str] = field(default_factory=list)
    detail: str = ""


@dataclass
class Package:
    """套餐"""
    id: str
    items: List[PackageItem] = field(default_factory=list)
    score: float = 0.0
    issues: List[ValidationIssue] = field(default_factory=list)
    is_valid: bool = True
    validation_breakdown: Optional["PackageValidationBreakdown"] = None
    profit_comparison: Optional["PackageProfitComparison"] = None

    @property
    def total_price(self) -> float:
        return sum(item.subtotal for item in self.items)

    @property
    def total_discounted(self) -> float:
        return sum(item.discounted_price for item in self.items)

    @property
    def total_savings(self) -> float:
        return self.total_price - self.total_discounted

    @property
    def total_cost(self) -> float:
        return sum(item.cost for item in self.items)

    @property
    def gross_profit(self) -> float:
        return self.total_discounted - self.total_cost

    @property
    def gross_margin(self) -> float:
        return self.gross_profit / self.total_discounted if self.total_discounted > 0 else 0.0

    def get_products_by_category(self, category: ProductCategory) -> List[PackageItem]:
        return [item for item in self.items if item.product.category == category]

    def get_all_time_slots(self) -> List[Tuple[PackageItem, TimeSlot]]:
        result = []
        for item in self.items:
            p = item.product
            if isinstance(p, CableCar) and p.time_slots:
                for ts in p.time_slots:
                    result.append((item, ts))
            elif isinstance(p, ShuttleBus) and p.time_slots:
                for ts in p.time_slots:
                    result.append((item, ts))
            elif isinstance(p, Restaurant) and p.seating_time_slots:
                for ts in p.seating_time_slots:
                    result.append((item, ts))
            elif isinstance(p, Performance) and p.schedule:
                for ts in p.schedule:
                    result.append((item, ts))
        return result


@dataclass
class BenchmarkComparison:
    """基准对比数据"""
    scenario_name: str
    avg_ticket_only_price: float
    avg_ticket_only_profit: float
    avg_package_price: float
    avg_package_profit: float
    upsell_rate: float
    visitor_savings_pct: float
    seasonality_impact: str


@dataclass
class InventoryImpact:
    """库存影响"""
    product_id: str
    product_name: str
    category: ProductCategory
    before_available: int
    reserved: int
    after_available: int


@dataclass
class DimensionCheckResult:
    """单个校验维度的结果"""
    dimension: str
    passed: bool
    level: str = "info"
    message: str = ""
    detail: str = ""
    issues: List[ValidationIssue] = field(default_factory=list)


@dataclass
class PackageValidationBreakdown:
    """套餐分维度校验结果 - 库存/时段/同类权益/优惠叠加/收益 五项逐项核对"""
    inventory: DimensionCheckResult = field(default_factory=lambda: DimensionCheckResult(
        dimension="inventory", passed=True, message="库存占用正常"))
    time_slot: DimensionCheckResult = field(default_factory=lambda: DimensionCheckResult(
        dimension="time_slot", passed=True, message="时段无冲突"))
    duplicate_rights: DimensionCheckResult = field(default_factory=lambda: DimensionCheckResult(
        dimension="duplicate_rights", passed=True, message="同类权益无重复"))
    coupon_stacking: DimensionCheckResult = field(default_factory=lambda: DimensionCheckResult(
        dimension="coupon_stacking", passed=True, message="优惠叠加合规"))
    revenue: DimensionCheckResult = field(default_factory=lambda: DimensionCheckResult(
        dimension="revenue", passed=True, message="收益达标"))

    @property
    def all_passed(self) -> bool:
        return all([
            self.inventory.passed,
            self.time_slot.passed,
            self.duplicate_rights.passed,
            self.coupon_stacking.passed,
            self.revenue.passed,
        ])

    def get_failed_dimensions(self) -> List[DimensionCheckResult]:
        return [d for d in [
            self.inventory, self.time_slot, self.duplicate_rights,
            self.coupon_stacking, self.revenue
        ] if not d.passed]

    def get_all_dimensions(self) -> List[DimensionCheckResult]:
        return [
            self.inventory, self.time_slot, self.duplicate_rights,
            self.coupon_stacking, self.revenue
        ]


@dataclass
class PackageProfitComparison:
    """单方案收益对比 - 与基准门票单独销售对比"""
    package_price: float = 0.0
    package_profit: float = 0.0
    ticket_only_price: float = 0.0
    ticket_only_profit: float = 0.0
    price_delta: float = 0.0
    profit_delta: float = 0.0
    upsell_rate: float = 0.0
    margin: float = 0.0
    verdict: str = ""
    detail: str = ""


@dataclass
class PackageReport:
    """套餐推荐报告"""
    scenario: Scenario
    recommendations: List[Package]
    invalid_attempts: List[Package]
    inventory_impacts: List[InventoryImpact]
    benchmark: BenchmarkComparison
    validation_breakdowns: Dict[str, PackageValidationBreakdown] = field(default_factory=dict)
    profit_comparisons: Dict[str, PackageProfitComparison] = field(default_factory=dict)
    timestamp: str = field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))


@dataclass
class TrafficImpact:
    """客流影响结构化指标 - 转化率/复购/客流带动"""
    season: Season
    demand_multiplier: float
    price_sensitivity: float
    inventory_pressure: float
    price_fit: float
    conversion_rate: float
    repeat_rate: float
    traffic_impact: float


@dataclass
class StrategyConfig:
    """经营策略配置 - 淡季促销/旺季控量等

    season: 客流季节(决定需求/价格敏感度/库存压力基础系数)
    discount_intensity: 额外促销优惠力度(0~0.5), 叠加在套餐实付之上
    inventory_pressure: 库存余量压力系数(>1 收紧控量, <1 释放余量)
    budget_multiplier: 游客预算缩放(反映淡旺季支付意愿差异)
    """
    key: str
    label: str
    season: Season
    discount_intensity: float = 0.0
    inventory_pressure: float = 1.0
    budget_multiplier: float = 1.0
    description: str = ""


@dataclass
class ComparisonConfig:
    """策略对比配置 - 同一批数据在多策略下的对比基线"""
    name: str
    description: str
    visitor: Visitor
    stay_days: int
    budget_min: float
    budget_max: float
    date: str
    preferred_tags: List[str] = field(default_factory=list)
    excluded_tags: List[str] = field(default_factory=list)
    strategies: List[StrategyConfig] = field(default_factory=list)


@dataclass
class StrategyResult:
    """单个策略的对比结果"""
    config: StrategyConfig
    scenario: Scenario
    recommended: List[Package]
    top_package: Optional[Package]
    base_price: float
    promotion_discount: float
    strategy_price: float
    strategy_cost: float
    strategy_profit: float
    base_profit: float
    visitor_savings: float
    discount_rate: float
    traffic: TrafficImpact
    benchmark: BenchmarkComparison
    inventory_impacts: List[InventoryImpact]
    inventory_tight_count: int
    notes: List[str] = field(default_factory=list)


@dataclass
class StrategyComparison:
    """策略对比报告"""
    config: ComparisonConfig
    results: List[StrategyResult]
    timestamp: str = field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
