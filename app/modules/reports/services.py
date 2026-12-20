from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import func, or_

from app.extensions import db
from app.modules.branches.models import Warehouse
from app.modules.customers.models import Customer, CustomerTransaction
from app.modules.expenses.models import Expense
from app.modules.inventory.models import StockBalance, StockMovement, Stocktake, StocktakeLine
from app.modules.products.models import Product
from app.modules.purchases.models import PurchaseInvoice, PurchaseInvoiceItem, SupplierPayment
from app.modules.sales.models import SalesInvoice, SalesInvoiceItem, SalesReturn, SalesReturnLine
from app.modules.suppliers.models import Supplier, SupplierTransaction
from app.modules.treasury.models import TreasuryVoucher


class ReportService:
    @staticmethod
    def date_range(args):
        date_from = args.get("date_from", "").strip()
        date_to = args.get("date_to", "").strip()
        start = datetime.fromisoformat(date_from) if date_from else None
        end = datetime.fromisoformat(date_to) + timedelta(days=1) if date_to else None
        return start, end

    @staticmethod
    def apply_filters(query, model, args, warehouse_column=None, date_column=None):
        warehouse_id = args.get("warehouse_id", type=int)
        branch_id = args.get("branch_id", type=int)
        if warehouse_id and warehouse_column is not None:
            query = query.filter(warehouse_column == warehouse_id)
        if branch_id and warehouse_column is not None:
            warehouse_alias = Warehouse
            query = query.join(warehouse_alias, warehouse_column == warehouse_alias.id).filter(warehouse_alias.branch_id == branch_id)
        date_from = args.get("date_from", "").strip()
        date_to = args.get("date_to", "").strip()
        if date_column is not None:
            if date_from:
                query = query.filter(date_column >= datetime.fromisoformat(date_from))
            if date_to:
                query = query.filter(date_column < datetime.fromisoformat(date_to) + timedelta(days=1))
        return query

    @staticmethod
    def decimal_sum(row_value):
        return Decimal(str(row_value or 0))

    @staticmethod
    def dashboard(args):
        now = datetime.now(timezone.utc)
        today = now.replace(hour=0, minute=0, second=0, microsecond=0)
        month = today.replace(day=1)
        active_statuses = ("approved", "paid")

        warehouse_id = args.get("warehouse_id", type=int)
        branch_id = args.get("branch_id", type=int)

        sales_today_query = db.session.query(func.coalesce(func.sum(SalesInvoice.total_amount), 0)).join(Warehouse, Warehouse.id == SalesInvoice.warehouse_id).filter(
            SalesInvoice.status.in_(active_statuses), SalesInvoice.created_at >= today
        )
        sales_month_query = db.session.query(func.coalesce(func.sum(SalesInvoice.total_amount), 0)).join(Warehouse, Warehouse.id == SalesInvoice.warehouse_id).filter(
            SalesInvoice.status.in_(active_statuses), SalesInvoice.created_at >= month
        )
        purchase_month_query = db.session.query(func.coalesce(func.sum(PurchaseInvoice.total_amount), 0)).join(Warehouse, Warehouse.id == PurchaseInvoice.warehouse_id).filter(
            PurchaseInvoice.status.in_(active_statuses), PurchaseInvoice.created_at >= month
        )
        receivables_query = db.session.query(func.coalesce(func.sum(SalesInvoice.total_amount - SalesInvoice.paid_amount), 0)).join(Warehouse, Warehouse.id == SalesInvoice.warehouse_id).filter(SalesInvoice.status.in_(active_statuses))
        supplier_due_query = db.session.query(func.coalesce(func.sum(PurchaseInvoice.total_amount - PurchaseInvoice.paid_amount), 0)).join(Warehouse, Warehouse.id == PurchaseInvoice.warehouse_id).filter(PurchaseInvoice.status.in_(active_statuses))

        if warehouse_id:
            sales_today_query = sales_today_query.filter(SalesInvoice.warehouse_id == warehouse_id)
            sales_month_query = sales_month_query.filter(SalesInvoice.warehouse_id == warehouse_id)
            purchase_month_query = purchase_month_query.filter(PurchaseInvoice.warehouse_id == warehouse_id)
            receivables_query = receivables_query.filter(SalesInvoice.warehouse_id == warehouse_id)
            supplier_due_query = supplier_due_query.filter(PurchaseInvoice.warehouse_id == warehouse_id)
        if branch_id:
            sales_today_query = sales_today_query.filter(Warehouse.branch_id == branch_id)
            sales_month_query = sales_month_query.filter(Warehouse.branch_id == branch_id)
            purchase_month_query = purchase_month_query.filter(Warehouse.branch_id == branch_id)
            receivables_query = receivables_query.filter(Warehouse.branch_id == branch_id)
            supplier_due_query = supplier_due_query.filter(Warehouse.branch_id == branch_id)

        stock_query = db.session.query(func.coalesce(func.sum(StockBalance.available_quantity * Product.cost_price), 0)).join(Product, Product.id == StockBalance.product_id).join(Warehouse, Warehouse.id == StockBalance.warehouse_id)
        if warehouse_id:
            stock_query = stock_query.filter(StockBalance.warehouse_id == warehouse_id)
        if branch_id:
            stock_query = stock_query.filter(Warehouse.branch_id == branch_id)

        expense_total = db.session.query(func.coalesce(func.sum(Expense.total_amount), 0)).filter(Expense.status == "approved", Expense.expense_date >= month).scalar()

        sales_revenue_query = db.session.query(func.coalesce(func.sum(SalesInvoice.total_amount), 0)).join(Warehouse, Warehouse.id == SalesInvoice.warehouse_id).filter(SalesInvoice.status.in_(active_statuses), SalesInvoice.created_at >= month)
        sales_cogs_query = db.session.query(func.coalesce(func.sum(SalesInvoice.cost_total), 0)).join(Warehouse, Warehouse.id == SalesInvoice.warehouse_id).filter(SalesInvoice.status.in_(active_statuses), SalesInvoice.created_at >= month)
        return_revenue_query = db.session.query(func.coalesce(func.sum(SalesReturnLine.quantity * SalesReturnLine.unit_price), 0)).join(SalesReturn, SalesReturn.id == SalesReturnLine.sales_return_id).join(Warehouse, Warehouse.id == SalesReturn.warehouse_id).filter(SalesReturn.status == "approved", SalesReturn.created_at >= month)
        return_cogs_query = db.session.query(func.coalesce(func.sum(SalesReturnLine.quantity * SalesInvoiceItem.unit_cost), 0)).join(SalesInvoiceItem, SalesInvoiceItem.id == SalesReturnLine.sales_invoice_item_id).join(SalesReturn, SalesReturn.id == SalesReturnLine.sales_return_id).join(Warehouse, Warehouse.id == SalesReturn.warehouse_id).filter(SalesReturn.status == "approved", SalesReturn.created_at >= month)

        if warehouse_id:
            sales_revenue_query = sales_revenue_query.filter(SalesInvoice.warehouse_id == warehouse_id)
            sales_cogs_query = sales_cogs_query.filter(SalesInvoice.warehouse_id == warehouse_id)
            return_revenue_query = return_revenue_query.filter(SalesReturn.warehouse_id == warehouse_id)
            return_cogs_query = return_cogs_query.filter(SalesReturn.warehouse_id == warehouse_id)
        if branch_id:
            sales_revenue_query = sales_revenue_query.filter(Warehouse.branch_id == branch_id)
            sales_cogs_query = sales_cogs_query.filter(Warehouse.branch_id == branch_id)
            return_revenue_query = return_revenue_query.filter(Warehouse.branch_id == branch_id)
            return_cogs_query = return_cogs_query.filter(Warehouse.branch_id == branch_id)

        sales_revenue = sales_revenue_query.scalar()
        sales_cogs = sales_cogs_query.scalar()
        return_revenue = return_revenue_query.scalar()
        return_cogs = return_cogs_query.scalar()
        gross_profit = (
            ReportService.decimal_sum(sales_revenue)
            - ReportService.decimal_sum(return_revenue)
            - ReportService.decimal_sum(sales_cogs)
            + ReportService.decimal_sum(return_cogs)
        )
        net_profit = gross_profit - ReportService.decimal_sum(expense_total)

        best_products = db.session.query(
            Product.id, Product.name, func.sum(SalesInvoiceItem.quantity).label("quantity"), func.sum(SalesInvoiceItem.line_total).label("amount")
        ).join(SalesInvoiceItem, SalesInvoiceItem.product_id == Product.id).join(SalesInvoice, SalesInvoice.id == SalesInvoiceItem.sales_invoice_id).filter(SalesInvoice.status.in_(active_statuses)).group_by(Product.id, Product.name).order_by(func.sum(SalesInvoiceItem.quantity).desc()).limit(5).all()

        low_stock_query = db.session.query(StockBalance, Product).join(Product, Product.id == StockBalance.product_id).join(Warehouse, Warehouse.id == StockBalance.warehouse_id).filter(StockBalance.available_quantity <= Product.minimum_stock)
        if warehouse_id:
            low_stock_query = low_stock_query.filter(StockBalance.warehouse_id == warehouse_id)
        if branch_id:
            low_stock_query = low_stock_query.filter(Warehouse.branch_id == branch_id)

        latest_invoices_query = SalesInvoice.query.join(Warehouse, Warehouse.id == SalesInvoice.warehouse_id).filter(SalesInvoice.status != "draft")
        if warehouse_id:
            latest_invoices_query = latest_invoices_query.filter(SalesInvoice.warehouse_id == warehouse_id)
        if branch_id:
            latest_invoices_query = latest_invoices_query.filter(Warehouse.branch_id == branch_id)
        latest_invoices = latest_invoices_query.order_by(SalesInvoice.created_at.desc()).limit(8).all()

        chart_period = args.get("period", "7d")
        if chart_period not in ("7d", "30d", "month"):
            chart_period = "7d"
        day_count = 7 if chart_period == "7d" else 30
        chart_start = month if chart_period == "month" else today - timedelta(days=day_count - 1)

        chart_sales_query = db.session.query(
            func.date(SalesInvoice.created_at).label("day"),
            func.sum(SalesInvoice.total_amount).label("amount"),
        ).join(Warehouse, Warehouse.id == SalesInvoice.warehouse_id).filter(
            SalesInvoice.status.in_(active_statuses),
            SalesInvoice.created_at >= chart_start,
            SalesInvoice.created_at < today + timedelta(days=1),
        )
        chart_purchases_query = db.session.query(
            func.date(PurchaseInvoice.created_at).label("day"),
            func.sum(PurchaseInvoice.total_amount).label("amount"),
        ).join(Warehouse, Warehouse.id == PurchaseInvoice.warehouse_id).filter(
            PurchaseInvoice.status.in_(active_statuses),
            PurchaseInvoice.created_at >= chart_start,
            PurchaseInvoice.created_at < today + timedelta(days=1),
        )
        if warehouse_id:
            chart_sales_query = chart_sales_query.filter(SalesInvoice.warehouse_id == warehouse_id)
            chart_purchases_query = chart_purchases_query.filter(PurchaseInvoice.warehouse_id == warehouse_id)
        if branch_id:
            chart_sales_query = chart_sales_query.filter(Warehouse.branch_id == branch_id)
            chart_purchases_query = chart_purchases_query.filter(Warehouse.branch_id == branch_id)

        sales_by_day = {
            str(row.day): ReportService.decimal_sum(row.amount)
            for row in chart_sales_query.group_by(func.date(SalesInvoice.created_at)).all()
        }
        purchases_by_day = {
            str(row.day): ReportService.decimal_sum(row.amount)
            for row in chart_purchases_query.group_by(func.date(PurchaseInvoice.created_at)).all()
        }
        chart = []
        for offset in range((today.date() - chart_start.date()).days + 1):
            day = (chart_start + timedelta(days=offset)).date()
            day_key = day.isoformat()
            chart.append({
                "date": day_key,
                "label": day.strftime("%d/%m") if chart_period != "7d" else (
                    "الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"
                )[day.weekday()],
                "sales": sales_by_day.get(day_key, Decimal("0")),
                "purchases": purchases_by_day.get(day_key, Decimal("0")),
            })
        chart_max = max(
            (max(item["sales"], item["purchases"]) for item in chart),
            default=Decimal("0"),
        )
        for item in chart:
            item["sales_percent"] = float(item["sales"] / chart_max * 100) if chart_max else 0
            item["purchases_percent"] = float(item["purchases"] / chart_max * 100) if chart_max else 0

        return {
            "sales_today": ReportService.decimal_sum(sales_today_query.scalar()),
            "sales_month": ReportService.decimal_sum(sales_month_query.scalar()),
            "purchases_month": ReportService.decimal_sum(purchase_month_query.scalar()),
            "stock_value": ReportService.decimal_sum(stock_query.scalar()),
            "receivables": ReportService.decimal_sum(receivables_query.scalar()),
            "supplier_due": ReportService.decimal_sum(supplier_due_query.scalar()),
            "expenses": ReportService.decimal_sum(expense_total),
            "gross_profit": gross_profit,
            "net_profit": net_profit,
            "best_products": best_products,
            "low_stock": low_stock_query.limit(8).all(),
            "latest_invoices": latest_invoices,
            "chart": chart,
            "chart_period": chart_period,
            "chart_sales_total": sum((item["sales"] for item in chart), Decimal("0")),
            "chart_purchases_total": sum((item["purchases"] for item in chart), Decimal("0")),
        }

    @staticmethod
    def sales(args, page=1, per_page=20):
        query = db.session.query(SalesInvoice, Customer, Warehouse).join(Customer, Customer.id == SalesInvoice.customer_id).join(Warehouse, Warehouse.id == SalesInvoice.warehouse_id)
        query = ReportService.apply_filters(query, SalesInvoice, args, SalesInvoice.warehouse_id, SalesInvoice.created_at)
        customer_id = args.get("customer_id", type=int)
        product_id = args.get("product_id", type=int)
        if customer_id:
            query = query.filter(SalesInvoice.customer_id == customer_id)
        if product_id:
            query = query.join(SalesInvoiceItem, SalesInvoiceItem.sales_invoice_id == SalesInvoice.id).filter(SalesInvoiceItem.product_id == product_id).distinct()
        return query.order_by(SalesInvoice.created_at.desc()).paginate(page=page, per_page=per_page, error_out=False)

    @staticmethod
    def purchases(args, page=1, per_page=20):
        query = db.session.query(PurchaseInvoice, Supplier, Warehouse).join(Supplier, Supplier.id == PurchaseInvoice.supplier_id).join(Warehouse, Warehouse.id == PurchaseInvoice.warehouse_id)
        query = ReportService.apply_filters(query, PurchaseInvoice, args, PurchaseInvoice.warehouse_id, PurchaseInvoice.created_at)
        supplier_id = args.get("supplier_id", type=int)
        product_id = args.get("product_id", type=int)
        if supplier_id:
            query = query.filter(PurchaseInvoice.supplier_id == supplier_id)
        if product_id:
            query = query.join(PurchaseInvoiceItem, PurchaseInvoiceItem.purchase_invoice_id == PurchaseInvoice.id).filter(PurchaseInvoiceItem.product_id == product_id).distinct()
        return query.order_by(PurchaseInvoice.created_at.desc()).paginate(page=page, per_page=per_page, error_out=False)

    @staticmethod
    def stock_movements(args, page=1, per_page=20):
        query = db.session.query(StockMovement).join(Warehouse, Warehouse.id == StockMovement.warehouse_id)
        query = ReportService.apply_filters(query, StockMovement, args, StockMovement.warehouse_id, StockMovement.created_at)
        product_id = args.get("product_id", type=int)
        if product_id:
            query = query.filter(StockMovement.product_id == product_id)
        return query.order_by(StockMovement.created_at.desc()).paginate(page=page, per_page=per_page, error_out=False)

    @staticmethod
    def expenses(args, page=1, per_page=20):
        query = Expense.query
        date_from = args.get("date_from", "").strip()
        date_to = args.get("date_to", "").strip()
        if date_from:
            query = query.filter(Expense.expense_date >= datetime.fromisoformat(date_from))
        if date_to:
            query = query.filter(Expense.expense_date < datetime.fromisoformat(date_to) + timedelta(days=1))
        return query.order_by(Expense.expense_date.desc()).paginate(page=page, per_page=per_page, error_out=False)

    @staticmethod
    def treasury(args, page=1, per_page=20):
        query = TreasuryVoucher.query
        date_from = args.get("date_from", "").strip()
        date_to = args.get("date_to", "").strip()
        if date_from:
            query = query.filter(TreasuryVoucher.created_at >= datetime.fromisoformat(date_from))
        if date_to:
            query = query.filter(TreasuryVoucher.created_at < datetime.fromisoformat(date_to) + timedelta(days=1))
        return query.order_by(TreasuryVoucher.created_at.desc()).paginate(page=page, per_page=per_page, error_out=False)

    @staticmethod
    def stagnant_products(args, days=90, limit=100):
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        recent_product_ids = db.session.query(SalesInvoiceItem.product_id).join(SalesInvoice, SalesInvoice.id == SalesInvoiceItem.sales_invoice_id).filter(SalesInvoice.created_at >= cutoff).distinct().subquery()
        query = db.session.query(Product, func.coalesce(func.sum(StockBalance.available_quantity), 0).label("quantity")).join(StockBalance, StockBalance.product_id == Product.id).join(Warehouse, Warehouse.id == StockBalance.warehouse_id).filter(~Product.id.in_(db.session.query(recent_product_ids.c.product_id)))
        warehouse_id = args.get("warehouse_id", type=int)
        branch_id = args.get("branch_id", type=int)
        if warehouse_id:
            query = query.filter(StockBalance.warehouse_id == warehouse_id)
        if branch_id:
            query = query.filter(Warehouse.branch_id == branch_id)
        return query.group_by(Product.id).having(func.sum(StockBalance.available_quantity) > 0).order_by(func.sum(StockBalance.available_quantity).desc()).limit(limit).all()
