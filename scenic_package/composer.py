"""套餐组合引擎 - 按画像、天数、预算筛选候选产品并组合套餐"""

from typing import List, Dict, Tuple, Optional
from itertools import combinations, product
import uuid
import copy

from .models import (
    ProductCategory, VisitorProfile, Season,
    Package, PackageItem, ValidationIssue,
    Ticket, CableCar, ShuttleBus, Hotel, Restaurant,
    Performance, Merchandise, Coupon, BaseProduct,
    Scenario, Season
)
from .validator import ConstraintValidator
from .data_loader import ScenicDataStore


class PackageComposer:
    """套餐组合引擎"""

    CATEGORY_CN = {
        ProductCategory.TICKET: "门票",
        ProductCategory.CABLE_CAR: "索道",
        ProductCategory.SHUTTLE_BUS: "摆渡车",
        ProductCategory.HOTEL: "酒店",
        ProductCategory.RESTAURANT: "餐饮",
        ProductCategory.PERFORMANCE: "演艺",
        ProductCategory.MERCHANDISE: "文创",
        ProductCategory.COUPON: "优惠券",
    }

    def __init__(self, data_store: ScenicDataStore):
        self.data_store = data_store
        self.validator = ConstraintValidator(inventory_store=data_store)

    def _filter_by_profile(self, products: List[BaseProduct], profile: VisitorProfile) -> List[BaseProduct]:
        """按游客画像筛选产品"""
        result = []
        for p in products:
            if not p.suitable_profiles or profile in p.suitable_profiles:
                result.append(p)
        return result

    def _filter_by_tags(self, products: List[BaseProduct],
                        preferred: List[str], excluded: List[str]) -> List[BaseProduct]:
        """按标签筛选"""
        result = []
        for p in products:
            if excluded and any(tag in excluded for tag in p.tags):
                continue
            result.append(p)
        return result

    def _filter_by_season(self, products: List[BaseProduct], season: Season) -> List[BaseProduct]:
        """按季节筛选"""
        result = []
        for p in products:
            if isinstance(p, Ticket):
                if season == Season.PEAK and p.is_offpeak_only:
                    continue
                if season == Season.OFF_PEAK and p.is_peak_only:
                    continue
            result.append(p)
        return result

    def _filter_candidates(self, scenario: Scenario) -> Dict[ProductCategory, List[BaseProduct]]:
        """筛选出所有候选产品"""
        v = scenario.visitor.profile
        pref = scenario.preferred_tags
        excl = scenario.excluded_tags
        season = scenario.season

        categories: Dict[ProductCategory, List[BaseProduct]] = {
            ProductCategory.TICKET: self._filter_by_season(
                self._filter_by_tags(self._filter_by_profile(self.data_store.tickets, v), pref, excl), season),
            ProductCategory.CABLE_CAR: self._filter_by_tags(
                self._filter_by_profile(self.data_store.cable_cars, v), pref, excl),
            ProductCategory.SHUTTLE_BUS: self._filter_by_tags(
                self._filter_by_profile(self.data_store.shuttle_buses, v), pref, excl),
            ProductCategory.HOTEL: self._filter_by_tags(
                self._filter_by_profile(self.data_store.hotels, v), pref, excl),
            ProductCategory.RESTAURANT: self._filter_by_tags(
                self._filter_by_profile(self.data_store.restaurants, v), pref, excl),
            ProductCategory.PERFORMANCE: self._filter_by_tags(
                self._filter_by_profile(self.data_store.performances, v), pref, excl),
            ProductCategory.MERCHANDISE: self._filter_by_tags(
                self._filter_by_profile(self.data_store.merchandise, v), pref, excl),
            ProductCategory.COUPON: self._filter_by_tags(
                self._filter_by_profile(self.data_store.coupons, v), pref, excl),
        }

        for cat in categories:
            categories[cat].sort(key=lambda x: x.price)

        return categories

    def _get_required_categories(self, scenario: Scenario) -> List[ProductCategory]:
        """获取必需类别"""
        required = [ProductCategory.TICKET]

        if scenario.stay_days >= 2:
            required.append(ProductCategory.HOTEL)

        if scenario.stay_days >= 1:
            required.append(ProductCategory.RESTAURANT)

        return required

    def _get_optional_categories(self) -> List[ProductCategory]:
        """获取可选类别"""
        return [
            ProductCategory.CABLE_CAR,
            ProductCategory.SHUTTLE_BUS,
            ProductCategory.PERFORMANCE,
            ProductCategory.MERCHANDISE,
        ]

    def _score_package(self, pkg: Package, scenario: Scenario) -> float:
        """对套餐进行评分"""
        score = 0.0
        budget_mid = (scenario.budget_min + scenario.budget_max) / 2

        price = pkg.total_discounted
        if scenario.budget_min <= price <= scenario.budget_max:
            score += 100
            price_distance = abs(price - budget_mid) / (scenario.budget_max - scenario.budget_min + 1)
            score += (1 - price_distance) * 50
        elif price < scenario.budget_min:
            score += max(0, 50 - (scenario.budget_min - price) * 2)
        else:
            score += max(0, 50 - (price - scenario.budget_max) * 2)

        score += pkg.gross_margin * 100
        score += pkg.total_savings * 0.1

        categories_used = set()
        for item in pkg.items:
            categories_used.add(item.product.category)
            tags = item.product.tags
            if scenario.preferred_tags:
                match_tags = [t for t in tags if t in scenario.preferred_tags]
                score += len(match_tags) * 20

        score += len(categories_used) * 15

        hotels = pkg.get_products_by_category(ProductCategory.HOTEL)
        restaurants = pkg.get_products_by_category(ProductCategory.RESTAURANT)
        cable_cars = pkg.get_products_by_category(ProductCategory.CABLE_CAR)
        buses = pkg.get_products_by_category(ProductCategory.SHUTTLE_BUS)
        performances = pkg.get_products_by_category(ProductCategory.PERFORMANCE)
        merch = pkg.get_products_by_category(ProductCategory.MERCHANDISE)

        needed_hotel_nights = max(0, scenario.stay_days - 1)
        if needed_hotel_nights > 0 and len(hotels) >= 1:
            score += 30
        if needed_hotel_nights == 0 and len(hotels) == 0:
            score += 10

        if len(restaurants) >= scenario.stay_days:
            score += 20

        if scenario.visitor.profile == VisitorProfile.FAMILY:
            if len(hotels) >= 1:
                score += 10
            if len(restaurants) >= scenario.stay_days * 2:
                score += 15
            for m in merch:
                if "亲子" in m.product.tags or "children" in m.product.tags:
                    score += 10

        if scenario.visitor.profile == VisitorProfile.PHOTOGRAPHY:
            if len(cable_cars) >= 1:
                score += 20
            for perf in performances:
                if "光影" in perf.product.tags or "夜景" in perf.product.tags:
                    score += 15

        if scenario.visitor.profile == VisitorProfile.STUDENT:
            if len(performances) >= 1:
                score += 25
            for m in merch:
                if "文化" in m.product.tags or "education" in m.product.tags:
                    score += 15

        pkg.score = score
        return score

    def _build_package(self, combo: List[BaseProduct], coupons: List[Coupon],
                       scenario: Scenario) -> Package:
        """根据产品组合构建套餐"""
        pkg = Package(id=f"pkg_{uuid.uuid4().hex[:8]}")
        people = scenario.visitor.total_people

        for p in combo:
            qty = 1
            day = 1

            if isinstance(p, Ticket):
                qty = people
            elif isinstance(p, Hotel):
                needed = max(1, scenario.stay_days - 1)
                hqty = 1
                if people > 1 and hasattr(p, 'capacity'):
                    hqty = max(1, (people + p.capacity - 1) // p.capacity)
                pkg.items.append(PackageItem(product=p, quantity=hqty, day_assignment=1))
                continue
            elif isinstance(p, (CableCar, ShuttleBus)):
                qty = people
            elif isinstance(p, Restaurant):
                qty = people
            elif isinstance(p, Performance):
                qty = people
            elif isinstance(p, Merchandise):
                qty = max(1, people // 2)

            pkg.items.append(PackageItem(product=p, quantity=qty, day_assignment=day))

        self._apply_coupons(pkg, coupons, scenario)
        return pkg

    def _apply_coupons(self, pkg: Package, coupons: List[Coupon], scenario: Scenario) -> None:
        """应用最佳优惠券组合"""
        if not coupons:
            return

        applicable_map: Dict[str, List[Coupon]] = {}
        for item in pkg.items:
            if item.product.category == ProductCategory.COUPON:
                continue
            applicable = []
            for c in coupons:
                if c.applicable_categories and item.product.category not in c.applicable_categories:
                    continue
                if item.subtotal < c.min_spend:
                    continue
                applicable.append(c)
            if applicable:
                applicable.sort(key=lambda x: self._calc_coupon_saving(x, item.subtotal), reverse=True)
                applicable_map[item.product.id] = applicable

        used_coupons: Dict[str, int] = {}
        for item in pkg.items:
            if item.product.id not in applicable_map:
                continue
            for c in applicable_map[item.product.id]:
                used_count = used_coupons.get(c.id, 0)
                if used_count >= c.max_usage_count:
                    continue
                if not c.stackable and any(not x.stackable for x in coupons
                                           if used_coupons.get(x.id, 0) > 0):
                    break
                item.applied_coupon = c
                used_coupons[c.id] = used_count + 1
                break

    def _calc_coupon_saving(self, coupon: Coupon, subtotal: float) -> float:
        if coupon.discount_type == "amount":
            return min(coupon.discount_value, subtotal)
        elif coupon.discount_type == "percent":
            return subtotal * coupon.discount_value
        return 0.0

    def compose(self, scenario: Scenario, max_candidates: int = 50) -> Tuple[List[Package], List[Package]]:
        """
        组合套餐
        返回: (有效推荐套餐列表, 无效套餐列表)
        """
        candidates = self._filter_candidates(scenario)
        required = self._get_required_categories(scenario)
        optional = self._get_optional_categories()

        for req in required:
            if not candidates.get(req):
                raise ValueError(f"必需类别 {self.CATEGORY_CN[req]} 没有可用产品，无法组合套餐")

        valid_packages: List[Package] = []
        invalid_packages: List[Package] = []
        seen_signatures = set()

        def _pkg_signature(items: List[PackageItem]) -> tuple:
            """生成套餐去重签名"""
            ids = sorted((it.product.id, it.quantity) for it in items)
            coupons = sorted(it.applied_coupon.id for it in items if it.applied_coupon)
            return (tuple(ids), tuple(coupons))

        def try_add_combo(selected_products: List[BaseProduct],
                          selected_coupons: List[Coupon]) -> None:
            if len(selected_products) < len(required):
                return
            pkg = self._build_package(selected_products, selected_coupons, scenario)

            sig = _pkg_signature(pkg.items)
            if sig in seen_signatures:
                return
            seen_signatures.add(sig)

            issues = self.validator.validate(pkg, scenario.season, scenario.visitor.total_people)
            pkg.issues = issues
            pkg.is_valid = not any(i.level == "error" for i in issues)

            self._score_package(pkg, scenario)

            if pkg.is_valid and scenario.budget_min <= pkg.total_discounted <= scenario.budget_max:
                valid_packages.append(pkg)
            elif not pkg.is_valid:
                invalid_packages.append(pkg)

        tickets_list = candidates[ProductCategory.TICKET]
        hotels_list = candidates[ProductCategory.HOTEL]
        restaurants_list = candidates[ProductCategory.RESTAURANT]
        coupon_list = candidates[ProductCategory.COUPON]

        optional_products = []
        for cat in optional:
            optional_products.extend(candidates.get(cat, []))

        tickets_sample = tickets_list[:min(3, len(tickets_list))]
        if scenario.stay_days > 1:
            hotels_sample = hotels_list[:min(3, len(hotels_list))] if hotels_list else [None]
        else:
            hotels_sample = [None]

        if ProductCategory.RESTAURANT in required:
            restaurant_combos = []
            max_rest = min(scenario.stay_days * 2, 4, len(restaurants_list))
            sample_rest = restaurants_list[:min(8, len(restaurants_list))]
            for r in sample_rest:
                restaurant_combos.append([r])
            if len(sample_rest) >= 2:
                for combo in combinations(sample_rest, 2):
                    restaurant_combos.append(list(combo))
            if len(sample_rest) >= 3 and scenario.stay_days >= 2:
                for combo in combinations(sample_rest, 3):
                    restaurant_combos.append(list(combo))
        else:
            restaurant_combos = [[]]

        optional_subsets: List[List[BaseProduct]] = [[]]
        for r in range(1, min(4, len(optional_products) + 1)):
            for combo in combinations(optional_products[:min(8, len(optional_products))], r):
                optional_subsets.append(list(combo))

        coupons_subsets: List[List[Coupon]] = [[]]
        for r in range(1, min(3, len(coupon_list) + 1)):
            for combo in combinations(coupon_list[:min(4, len(coupon_list))], r):
                coupons_subsets.append(list(combo))

        for ticket in tickets_sample:
            for hotel in hotels_sample:
                for rest_combo in restaurant_combos:
                    for opt_combo in optional_subsets[:max_candidates]:
                        products = [ticket]
                        if hotel:
                            products.append(hotel)
                        products.extend(rest_combo)
                        products.extend(opt_combo)
                        for coup_combo in coupons_subsets:
                            try_add_combo(products, coup_combo)

        valid_packages.sort(key=lambda p: p.score, reverse=True)
        invalid_packages.sort(key=lambda p: len(p.issues))

        return valid_packages[:10], invalid_packages[:10]
