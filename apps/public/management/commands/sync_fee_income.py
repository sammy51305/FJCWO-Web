"""
manage.py sync_fee_income
=========================
補登「團費已繳、收支明細卻沒有這筆收入」的漏網之魚（2026-11-20 回饋）。

正常操作（幹部登記已繳、確認團員申報、試算表匯入）都會自動產生收入；
漏掉的通常是在 Django Admin 直接把團費改成已繳（2026-11-20 起後台也會同步，但之前改的不會）。

只處理「狀態為已繳」的團費：
- 沒有對應收入 → 補一筆（金額＝團費金額、日期＝繳費日，與網站操作同一套邏輯）
- 有對應收入但金額不一致 → 改成團費金額

使用方式：
    python manage.py sync_fee_income                                # 只列出會補哪些，不動資料庫（預設）
    python manage.py sync_fee_income --apply --operator <幹部帳號>  # 實際寫入
補登的收入「建立者」記為該筆的收款幹部；沒有收款幹部（例如轉帳）時記為 --operator。
可重複執行：已補過的不會再補第二筆。

重複檢查（2026-12 回饋：同一人同一期的團費收入在收支明細出現兩筆）：
每次執行都會一併列出「同一人同一期多出來的團費收入」——說明文字指向某筆已繳團費、
卻沒有接到那筆團費的收入（團費已經有自己的收入了）。這些是多記的，列出收支明細 id，
**只列出、不刪除**，由管理員確認後到收支明細刪除。
另外若有兩筆不同團費（不同帳號）的收入說明一模一樣，代表系統裡有同名的兩個帳號，也會提醒。
"""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from collections import defaultdict

from apps.accounts.models import User
from apps.finance.models import FinanceCategory, FinanceRecord, MembershipFee
from apps.finance.views import _sync_fee_income, fee_income_description


class Command(BaseCommand):
    help = '補登已繳團費缺少的收支明細收入（預設只列出，加 --apply 才寫入）'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='實際寫入資料庫')
        parser.add_argument('--operator', help='幹部帳號（--apply 時必填），記為沒有收款幹部那幾筆收入的建立者')

    def handle(self, *args, apply=False, operator=None, **options):
        operator_user = None
        if apply:
            if not operator:
                raise CommandError('加 --apply 時請一併給 --operator <幹部帳號>。')
            operator_user = User.objects.filter(username=operator).first()
            if operator_user is None:
                raise CommandError(f'找不到帳號「{operator}」。')
            if not operator_user.is_officer:
                raise CommandError(f'「{operator}」不是幹部，不能執行補登。')

        fees = (
            MembershipFee.objects.filter(status=MembershipFee.Status.PAID)
            .select_related('member', 'period', 'finance_record', 'collected_by')
            .order_by('period__year', 'period__term', 'member__name')
        )
        self._report_duplicates(fees)

        todo = []
        for fee in fees:
            rec = fee.finance_record
            if rec is None:
                todo.append((fee, '缺收入'))
            elif rec.amount != fee.amount:
                todo.append((fee, f'收入金額 {rec.amount:.0f} ≠ 團費 {fee.amount:.0f}'))

        if not todo:
            self.stdout.write(self.style.SUCCESS('所有已繳團費都有對應的收支明細收入，不需要補登。'))
            return

        for fee, reason in todo:
            self.stdout.write(
                f'  {fee.period}  {fee.member.name}  {fee.amount:.0f} 元'
                f'  繳費日 {fee.paid_at or "（未填，以今天入帳）"}  → {reason}'
            )

        if not apply:
            self.stdout.write(self.style.WARNING(
                f'共 {len(todo)} 筆需要補登。這次只是列出，沒有寫入；'
                f'確認無誤後加上 --apply --operator <幹部帳號> 再跑一次。'
            ))
            return

        with transaction.atomic():
            for fee, _ in todo:
                _sync_fee_income(fee, fee.collected_by or operator_user)
        self.stdout.write(self.style.SUCCESS(f'已補登 {len(todo)} 筆團費收入。'))

    def _report_duplicates(self, fees):
        """列出同一人同一期多出來的團費收入（只列不刪）。"""
        by_desc = defaultdict(list)          # 說明文字 → 已繳團費
        for fee in fees:
            by_desc[fee_income_description(fee)].append(fee)

        unlinked = (
            FinanceRecord.objects.filter(
                type=FinanceRecord.Type.INCOME,
                category=FinanceCategory.membership(),
                membership_fee__isnull=True,
                description__in=list(by_desc),
            )
            .order_by('date', 'id')
        )
        extras = []
        for rec in unlinked:
            linked = [f for f in by_desc[rec.description] if f.finance_record_id]
            if linked:
                extras.append((rec, linked[0]))

        same_name = {d: fs for d, fs in by_desc.items() if len(fs) > 1}

        if not extras and not same_name:
            self.stdout.write(self.style.SUCCESS('沒有同一人同一期重複的團費收入。'))
            return

        if extras:
            self.stdout.write(self.style.WARNING(
                f'同一人同一期重複的團費收入 {len(extras)} 筆（團費已有自己的收入，這幾筆是多出來的，可刪）：'
            ))
            for rec, fee in extras:
                keep = fee.finance_record
                self.stdout.write(
                    f'  可刪 → 收支明細 id={rec.pk}  {rec.date}  {rec.amount:.0f} 元  「{rec.description}」'
                    f'  登記者 {rec.created_by}'
                    f'\n         保留 id={keep.pk}  {keep.date}  {keep.amount:.0f} 元（團費 id={fee.pk}，繳費日 {fee.paid_at}）'
                )
            self.stdout.write('  本指令不會刪除，請管理員確認後到「收支明細」逐筆刪除。')
        for desc, fs in same_name.items():
            ids = '、'.join(f'團員 id={f.member_id}' for f in fs)
            self.stdout.write(self.style.WARNING(
                f'「{desc}」對應到 {len(fs)} 筆不同的已繳團費（{ids}）：系統裡可能有同名的兩個帳號，請確認是否為同一人。'
            ))
