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
    Scenario, Season, InventoryItem,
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

    def _is_child_only(self, p: BaseProduct) -> bool:
        """判断产品是否仅适用于儿童/学生"""
        tags = set(p.tags)
        if "儿童" in tags or "学生" in tags:
            return True
        profiles = set(p.suitable_profiles)
        if profiles and profiles <= {VisitorProfile.FAMILY, VisitorProfile.STUDENT}:
            if "儿童" in tags or "学生" in tags:
                return True
        return False

    def _is_senior_only(self, p: BaseProduct) -> bool:
        """判断产品是否仅适用于老人"""
        tags = set(p.tags)
        if "老人" in tags or "老年" in tags:
            return True
        profiles = set(p.suitable_profiles)
        if profiles and profiles == {VisitorProfile.ELDERLY}:
            return True
        return False

    def _is_adult_general(self, p: BaseProduct) -> bool:
        """判断产品是否是通用/成人产品（不含儿童/老人专属标签）"""
        return not self._is_child_only(p) and not self._is_senior_only(p)

    def _calc_person_qty_breakdown(self, p: BaseProduct, scenario: Scenario) -> Tuple[int, int, int, int]:
        """
        计算产品在当前场景下的成人/儿童/老人数量拆分
        返回: (total_qty, adult_qty, child_qty, senior_qty)
        """
        adults = scenario.visitor.adults
        children = scenario.visitor.children
        seniors = scenario.visitor.seniors
        total = scenario.visitor.total_people

        if isinstance(p, Hotel):
            needed = max(1, scenario.stay_days - 1)
            hqty = 1
            if total > 1 and hasattr(p, 'capacity'):
                hqty = max(1, (total + p.capacity - 1) // p.capacity)
            return (hqty, 0, 0, 0)

        if isinstance(p, Merchandise):
            qty = max(1, total // 2)
            return (qty, 0, 0, 0)

        is_child = self._is_child_only(p)
        is_senior = self._is_senior_only(p)

        if isinstance(p, Ticket):
            if is_child:
                return (children, 0, children, 0)
            if is_senior:
                return (seniors, 0, 0, seniors)
            adult_senior = adults + seniors
            return (adult_senior, adults + seniors, 0, 0)

        if isinstance(p, Restaurant):
            if is_child:
                return (children, 0, children, 0)
            if is_senior:
                return (seniors, 0, 0, seniors)
            return (total, adults, children, seniors)

        if isinstance(p, (CableCar, ShuttleBus, Performance)):
            if is_child:
                return (children, 0, children, 0)
            if is_senior:
                return (seniors, 0, 0, seniors)
            return (total, adults, children, seniors)

        return (1, 0, 0, 0)

    def _build_package(self, combo: List[BaseProduct], coupons: List[Coupon],
                       scenario: Scenario) -> Package:
        """根据产品组合构建套餐"""
        pkg = Package(id=f"pkg_{uuid.uuid4().hex[:8]}")

        for p in combo:
            if isinstance(p, Hotel):
                needed = max(1, scenario.stay_days - 1)
                hqty = 1
                if scenario.visitor.total_people > 1 and hasattr(p, 'capacity'):
                    hqty = max(1, (scenario.visitor.total_people + p.capacity - 1) // p.capacity)
                pkg.items.append(PackageItem(
                    product=p, quantity=hqty, day_assignment=1,
                    adult_qty=0, child_qty=0, senior_qty=0,
                ))
                continue

            qty, adult_q, child_q, senior_q = self._calc_person_qty_breakdown(p, scenario)
            if qty <= 0:
                continue

            day = 1
            pkg.items.append(PackageItem(
                product=p, quantity=qty, day_assignment=day,
                adult_qty=adult_q, child_qty=child_q, senior_qty=senior_q,
            ))

        self._apply_coupons(pkg, coupons, scenario)
        return pkg

    def _apply_coupons(self, pkg: Package, coupons: List[Coupon], scenario: Scenario) -> None:
        """应用最佳优惠券组合 - 按全套餐最大化节省，避免重复计算"""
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
        non_stackable_used = False

        items_sorted = sorted(
            [it for it in pkg.items if it.product.id in applicable_map],
            key=lambda it: it.subtotal, reverse=True,
        )

        for item in items_sorted:
            applied_ok = False
            for c in applicable_map[item.product.id]:
                used_count = used_coupons.get(c.id, 0)
                if used_count >= c.max_usage_count:
                    continue

                if not c.stackable:
                    if non_stackable_used:
                        continue
                    item.applied_coupon = c
                    used_coupons[c.id] = used_count + 1
                    non_stackable_used = True
                    applied_ok = True
                    break
                else:
                    if non_stackable_used:
                        continue
                    item.applied_coupon = c
                    used_coupons[c.id] = used_count + 1
                    applied_ok = True
                    break

            if applied_ok:
                continue

            for c in applicable_map[item.product.id]:
                if c.stackable and not non_stackable_used:
                    used_count = used_coupons.get(c.id, 0)
                    if used_count < c.max_usage_count:
                        item.applied_coupon = c
                        used_coupons[c.id] = used_count + 1
                        break

    def _calc_coupon_saving(self, coupon: Coupon, subtotal: float) -> float:
        if coupon.discount_type == "amount":
            return min(coupon.discount_value, subtotal)
        elif coupon.discount_type == "percent":
            return subtotal * coupon.discount_value
        return 0.0

    def _snapshot_inventory(self, season: Season) -> Dict[str, int]:
        """对当前库存做快照，用于逐套餐扣减"""
        snap: Dict[str, int] = {}
        for pid, inv in self.data_store.inventory.items():
            if season == Season.PEAK:
                snap[pid] = max(0, inv.peak_available)
            elif season == Season.OFF_PEAK:
                snap[pid] = max(0, inv.offpeak_available)
            else:
                snap[pid] = max(0, inv.available)
        return snap

    def _check_inventory_against_snapshot(
            self, pkg: Package, snapshot: Dict[str, int]) -> List[ValidationIssue]:
        """根据库存快照检查是否还有足够余量"""
        issues: List[ValidationIssue] = []
        for item in pkg.items:
            pid = item.product.id
            if pid not in snapshot:
                continue
            avail = snapshot[pid]
            qty = item.quantity
            if qty > avail:
                shortage = qty - avail
                issues.append(ValidationIssue(
                    level="error",
                    code="INVENTORY_EXHAUSTED_BY_OTHER_PLANS",
                    message=(f"库存已被其他推荐方案占用: {item.product.name}"
                             f"（缺 {shortage} 份）"),
                    products=[pid],
                    detail=(f"本方案需要 {qty} 份，但其余推荐方案已占用相关库存，"
                            f"当前剩余 {avail} 份，缺口 {shortage} 份")
                ))
        return issues

    def _deduct_inventory_snapshot(self, pkg: Package, snapshot: Dict[str, int]) -> None:
        """在库存快照中扣减某套餐所需库存"""
        for item in pkg.items:
            pid = item.product.id
            if pid in snapshot:
                snapshot[pid] = max(0, snapshot[pid] - item.quantity)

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

        all_packages: List[Package] = []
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

            breakdown = self.validator.validate_with_breakdown(
                pkg, scenario.season, scenario.visitor.total_people,
                adults=scenario.visitor.adults,
                children=scenario.visitor.children,
                seniors=scenario.visitor.seniors,
            )
            pkg.validation_breakdown = breakdown

            issues: List[ValidationIssue] = []
            for dim in breakdown.get_all_dimensions():
                issues.extend(dim.issues)
            pkg.issues = issues
            pkg.is_valid = not any(i.level == "error" for i in issues)

            self._score_package(pkg, scenario)

            if pkg.is_valid and scenario.budget_min <= pkg.total_discounted <= scenario.budget_max:
                all_packages.append(pkg)
            elif not pkg.is_valid:
                invalid_packages.append(pkg)

        tickets_list = candidates[ProductCategory.TICKET]
        hotels_list = candidates[ProductCategory.HOTEL]
        restaurants_list = candidates[ProductCategory.RESTAURANT]
        coupon_list = candidates[ProductCategory.COUPON]

        optional_products = []
        for cat in optional:
            optional_products.extend(candidates.get(cat, []))

        profile = scenario.visitor.profile
        children = scenario.visitor.children
        adults = scenario.visitor.adults
        seniors = scenario.visitor.seniors

        adult_tickets = [t for t in tickets_list if self._is_adult_general(t)]
        child_tickets = [t for t in tickets_list if self._is_child_only(t)]
        senior_tickets = [t for t in tickets_list if self._is_senior_only(t)]

        ticket_group_options: List[List[BaseProduct]] = []
        need_child = (profile == VisitorProfile.FAMILY and children > 0) or (profile == VisitorProfile.STUDENT)
        need_senior = seniors > 0

        if need_child or need_senior:
            adult_sample = adult_tickets[:min(3, len(adult_tickets))] if adult_tickets else []
            child_sample = child_tickets[:min(2, len(child_tickets))] if child_tickets else []
            senior_sample = senior_tickets[:min(2, len(senior_tickets))] if senior_tickets else []

            for at in adult_sample:
                if need_child and child_sample:
                    for ct in child_sample:
                        group = [at, ct]
                        if need_senior and senior_sample:
                            for st in senior_sample:
                                ticket_group_options.append(group + [st])
                        else:
                            ticket_group_options.append(group)
                elif need_senior and senior_sample:
                    for st in senior_sample:
                        ticket_group_options.append([at, st])
                else:
                    ticket_group_options.append([at])

            if not ticket_group_options:
                ticket_group_options = [[t] for t in tickets_list[:min(3, len(tickets_list))]]
        else:
            sample = tickets_list[:min(3, len(tickets_list))]
            ticket_group_options = [[t] for t in sample]

        adult_restaurants = [r for r in restaurants_list if self._is_adult_general(r)]
        child_restaurants = [r for r in restaurants_list if self._is_child_only(r)]

        restaurants_sample = restaurants_list[:min(8, len(restaurants_list))]
        if ProductCategory.RESTAURANT in required:
            restaurant_combos = []
            max_rest = min(scenario.stay_days * 2, 4, len(restaurants_sample))

            for r in restaurants_sample:
                restaurant_combos.append([r])
            if len(restaurants_sample) >= 2:
                for combo in combinations(restaurants_sample, 2):
                    restaurant_combos.append(list(combo))
            if len(restaurants_sample) >= 3 and scenario.stay_days >= 2:
                for combo in combinations(restaurants_sample, 3):
                    restaurant_combos.append(list(combo))

            if need_child and child_restaurants:
                extra_combos = []
                child_sample = child_restaurants[:min(2, len(child_restaurants))]
                adult_sample = adult_restaurants[:min(3, len(adult_restaurants))]
                for cr in child_sample:
                    for ar in adult_sample:
                        extra_combos.append([ar, cr])
                    for combo in combinations(adult_sample, min(2, len(adult_sample))):
                        extra_combos.append(list(combo) + [cr])
                restaurant_combos.extend(extra_combos)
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

        if scenario.stay_days > 1:
            hotels_sample = hotels_list[:min(3, len(hotels_list))] if hotels_list else [None]
        else:
            hotels_sample = [None]

        for ticket_group in ticket_group_options:
            for hotel in hotels_sample:
                for rest_combo in restaurant_combos:
                    for opt_combo in optional_subsets[:max_candidates]:
                        products = list(ticket_group)
                        if hotel:
                            products.append(hotel)
                        products.extend(rest_combo)
                        products.extend(opt_combo)
                        for coup_combo in coupons_subsets:
                            try_add_combo(products, coup_combo)

        all_packages.sort(key=lambda p: p.score, reverse=True)

        inventory_snapshot = self._snapshot_inventory(scenario.season)
        valid_packages: List[Package] = []
        inventory_rejected: List[Package] = []

        for pkg in all_packages:
            extra_issues = self._check_inventory_against_snapshot(pkg, inventory_snapshot)
            if extra_issues:
                for issue in extra_issues:
                    pkg.issues.append(issue)
                if pkg.validation_breakdown:
                    pkg.validation_breakdown.inventory.passed = False
                    pkg.validation_breakdown.inventory.level = "error"
                    pkg.validation_breakdown.inventory.message = (
                        "库存已被其他推荐方案占用")
                    pkg.validation_breakdown.inventory.detail = "; ".join(
                        i.message for i in extra_issues)
                    pkg.validation_breakdown.inventory.issues.extend(extra_issues)
                pkg.is_valid = False
                inventory_rejected.append(pkg)
            else:
                self._deduct_inventory_snapshot(pkg, inventory_snapshot)
                valid_packages.append(pkg)
                if len(valid_packages) >= 10:
                    break

        invalid_packages.extend(inventory_rejected)
        invalid_packages.sort(key=lambda p: len(p.issues))

        return valid_packages[:10], invalid_packages[:10]
