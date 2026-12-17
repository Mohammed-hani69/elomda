from datetime import datetime, timedelta

from flask import Blueprint, Response, flash, redirect, render_template, request, url_for
from sqlalchemy import func

from app.extensions import db
from app.modules.auth.decorators import permission_required
from app.modules.branches.models import Branch, Warehouse
from app.modules.customers.models import Customer
from app.modules.expenses.models import Expense
from app.modules.inventory.models import StockBalance, StockMovement, Stocktake
from app.modules.products.models import Product
from app.modules.purchases.models import PurchaseInvoice
from app.modules.reports.services import ReportService
from app.modules.sales.models import SalesInvoice, SalesInvoiceItem, SalesReturn, SalesReturnLine
from app.modules.suppliers.models import Supplier


reports_bp = Blueprint("reports", __name__, url_prefix="/reports")

REPORT_NAMES = {
    "sales": "تقرير المبيعات",
    "purchases": "تقرير المشتريات",
    "profits": "تقرير الأرباح",
    "products": "تقرير المنتجات",
    "stock_movements": "تقرير حركة المخزون",
    "stocktake": "تقرير الجرد",
    "customers": "تقرير العملاء",
    "suppliers": "تقرير الموردين",
    "expenses": "تقرير المصروفات",
    "treasury": "تقرير الخزينة",
    "stagnant": "تقرير المنتجات الراكدة",
}


def report_context():
    return {
        "branches": Branch.query.filter_by(is_active=True).order_by(Branch.name.asc()).all(),
        "warehouses": Warehouse.query.filter_by(is_active=True).order_by(Warehouse.name.asc()).all(),
        "products": Product.query.filter_by(is_active=True).order_by(Product.name.asc()).all(),
        "customers": Customer.query.filter_by(is_active=True).order_by(Customer.name.asc()).all(),
        "suppliers": Supplier.query.filter_by(is_active=True).order_by(Supplier.name.asc()).all(),
    }


def paginate_args():
    return int(request.args.get("page", 1))


@reports_bp.route("/<report_type>", methods=["GET"])
@permission_required("accounting.view")
def report(report_type):
    if report_type not in REPORT_NAMES:
        flash("نوع التقرير غير معروف", "error")
        return redirect(url_for("reports.report", report_type="sales"))

    page = paginate_args()
    data = None
    pagination = None
    rows = []

    if report_type == "sales":
        pagination = ReportService.sales(request.args, page=page)
        rows = [{"invoice": invoice, "customer": customer, "warehouse": warehouse} for invoice, customer, warehouse in pagination.items]
    elif report_type == "purchases":
        pagination = ReportService.purchases(request.args, page=page)
        rows = [{"invoice": invoice, "supplier": supplier, "warehouse": warehouse} for invoice, supplier, warehouse in pagination.items]
    elif report_type == "expenses":
        pagination = ReportService.expenses(request.args, page=page)
        rows = [{"expense": expense} for expense in pagination.items]
    elif report_type == "stock_movements":
        pagination = ReportService.stock_movements(request.args, page=page)
        rows = [{"movement": movement} for movement in pagination.items]
    elif report_type == "treasury":
        pagination = ReportService.treasury(request.args, page=page)
        rows = [{"voucher": voucher} for voucher in pagination.items]
    elif report_type == "stocktake":
        query = Stocktake.query
        warehouse_id = request.args.get("warehouse_id", type=int)
        branch_id = request.args.get("branch_id", type=int)
        date_from = request.args.get("date_from", "").strip()
        date_to = request.args.get("date_to", "").strip()
        if warehouse_id:
            query = query.filter_by(warehouse_id=warehouse_id)
        if branch_id:
            query = query.join(Warehouse, Warehouse.id == Stocktake.warehouse_id).filter(Warehouse.branch_id == branch_id)
        if date_from:
            query = query.filter(Stocktake.created_at >= datetime.fromisoformat(date_from))
        if date_to:
            query = query.filter(Stocktake.created_at < datetime.fromisoformat(date_to) + timedelta(days=1))
        pagination = query.order_by(Stocktake.created_at.desc()).paginate(page=page, per_page=20, error_out=False)
        rows = [{"stocktake": stocktake} for stocktake in pagination.items]
    elif report_type == "customers":
        query = db.session.query(Customer, func.coalesce(func.sum(SalesInvoice.total_amount), 0).label("sales_total"), func.coalesce(func.sum(SalesInvoice.total_amount - SalesInvoice.paid_amount), 0).label("balance")).outerjoin(SalesInvoice, SalesInvoice.customer_id == Customer.id).group_by(Customer.id)
        customer_id = request.args.get("customer_id", type=int)
        if customer_id:
            query = query.filter(Customer.id == customer_id)
        pagination = query.order_by(Customer.name.asc()).paginate(page=page, per_page=20, error_out=False)
        rows = [{"customer": customer, "sales_total": sales_total, "balance": balance} for customer, sales_total, balance in pagination.items]
    elif report_type == "suppliers":
        query = db.session.query(Supplier, func.coalesce(func.sum(PurchaseInvoice.total_amount), 0).label("purchase_total"), func.coalesce(func.sum(PurchaseInvoice.total_amount - PurchaseInvoice.paid_amount), 0).label("balance")).outerjoin(PurchaseInvoice, PurchaseInvoice.supplier_id == Supplier.id).group_by(Supplier.id)
        supplier_id = request.args.get("supplier_id", type=int)
        if supplier_id:
            query = query.filter(Supplier.id == supplier_id)
        pagination = query.order_by(Supplier.name.asc()).paginate(page=page, per_page=20, error_out=False)
        rows = [{"supplier": supplier, "purchase_total": purchase_total, "balance": balance} for supplier, purchase_total, balance in pagination.items]
    elif report_type == "products":
        query = db.session.query(Product, func.coalesce(func.sum(StockBalance.available_quantity), 0).label("quantity"), func.coalesce(func.sum(StockBalance.available_quantity * Product.cost_price), 0).label("value")).outerjoin(StockBalance, StockBalance.product_id == Product.id).group_by(Product.id)
        product_id = request.args.get("product_id", type=int)
        warehouse_id = request.args.get("warehouse_id", type=int)
        branch_id = request.args.get("branch_id", type=int)
        if product_id:
            query = query.filter(Product.id == product_id)
        if warehouse_id:
            query = query.filter(StockBalance.warehouse_id == warehouse_id)
        if branch_id:
            query = query.join(Warehouse, Warehouse.id == StockBalance.warehouse_id).filter(Warehouse.branch_id == branch_id)
        pagination = query.order_by(Product.name.asc()).paginate(page=page, per_page=20, error_out=False)
        rows = [{"product": product, "quantity": quantity, "value": value} for product, quantity, value in pagination.items]
    elif report_type == "profits":
        start = request.args.get("date_from", "").strip()
        end = request.args.get("date_to", "").strip()
        sales_query = db.session.query(func.coalesce(func.sum(SalesInvoice.total_amount), 0), func.coalesce(func.sum(SalesInvoice.cost_total), 0)).filter(SalesInvoice.status.in_(('approved', 'paid')))
        expense_query = db.session.query(func.coalesce(func.sum(Expense.total_amount), 0)).filter(Expense.status == 'approved')
        if start:
            sales_query = sales_query.filter(SalesInvoice.created_at >= datetime.fromisoformat(start))
            expense_query = expense_query.filter(Expense.expense_date >= datetime.fromisoformat(start))
        if end:
            sales_query = sales_query.filter(SalesInvoice.created_at < datetime.fromisoformat(end) + timedelta(days=1))
            expense_query = expense_query.filter(Expense.expense_date < datetime.fromisoformat(end) + timedelta(days=1))
        sales_total, cogs = sales_query.one()
        expense_total = expense_query.scalar()
        return_revenue = db.session.query(func.coalesce(func.sum(SalesReturnLine.quantity * SalesReturnLine.unit_price), 0)).join(SalesReturn, SalesReturn.id == SalesReturnLine.sales_return_id).filter(SalesReturn.status == 'approved').scalar()
        return_cogs = db.session.query(func.coalesce(func.sum(SalesReturnLine.quantity * SalesInvoiceItem.unit_cost), 0)).join(SalesInvoiceItem, SalesInvoiceItem.id == SalesReturnLine.sales_invoice_item_id).join(SalesReturn, SalesReturn.id == SalesReturnLine.sales_return_id).filter(SalesReturn.status == 'approved').scalar()
        net = (sales_total or 0) - (return_revenue or 0) - (cogs or 0) + (return_cogs or 0) - (expense_total or 0)
        rows = [{"sales": sales_total or 0, "cogs": cogs or 0, "returns": return_revenue or 0, "expenses": expense_total or 0, "net_profit": net}]
    elif report_type == "stagnant":
        rows = [{"product": product, "quantity": quantity} for product, quantity in ReportService.stagnant_products(request.args)]

    context = report_context()
    context.update({"report_type": report_type, "report_name": REPORT_NAMES[report_type], "rows": rows, "pagination": pagination, "data": data})
    return render_template("modules/reports/report.html", **context)


@reports_bp.route("/<report_type>/print", methods=["GET"])
@permission_required("accounting.view")
def print_report(report_type):
    if report_type not in REPORT_NAMES:
        return redirect(url_for("reports.report", report_type="sales"))

    headings = []
    rows = []
    if report_type == "sales":
        pagination = ReportService.sales(request.args, per_page=1000)
        headings = ["المرجع", "العميل", "المخزن", "الحالة", "الإجمالي", "التاريخ"]
        rows = [[item.reference, customer.name, warehouse.name, item.status, item.total_amount, item.created_at.strftime("%Y-%m-%d %H:%M")] for item, customer, warehouse in pagination.items]
    elif report_type == "purchases":
        pagination = ReportService.purchases(request.args, per_page=1000)
        headings = ["المرجع", "المورد", "المخزن", "الحالة", "الإجمالي", "التاريخ"]
        rows = [[item.reference, supplier.name, warehouse.name, item.status, item.total_amount, item.created_at.strftime("%Y-%m-%d %H:%M")] for item, supplier, warehouse in pagination.items]
    elif report_type == "expenses":
        pagination = ReportService.expenses(request.args, per_page=1000)
        headings = ["المرجع", "التصنيف", "الإجمالي", "الحالة", "التاريخ"]
        rows = [[item.reference, item.category.name if item.category else "", item.total_amount, item.status, item.expense_date.strftime("%Y-%m-%d %H:%M")] for item in pagination.items]
    elif report_type == "stock_movements":
        pagination = ReportService.stock_movements(request.args, per_page=1000)
        headings = ["المرجع", "النوع", "الاتجاه", "الكمية", "التاريخ"]
        rows = [[movement.id, movement.movement_type, movement.direction, movement.quantity, movement.created_at.strftime("%Y-%m-%d %H:%M")] for movement in pagination.items]
    elif report_type == "treasury":
        pagination = ReportService.treasury(request.args, per_page=1000)
        headings = ["المرجع", "النوع", "المبلغ", "الحالة", "التاريخ"]
        rows = [[voucher.reference, voucher.voucher_type, voucher.amount, voucher.status, voucher.created_at.strftime("%Y-%m-%d %H:%M")] for voucher in pagination.items]
    else:
        headings = ["التقرير"]
        rows = [[REPORT_NAMES[report_type]]]

    return render_template("modules/reports/print.html", report_name=REPORT_NAMES[report_type], headings=headings, rows=rows)


@reports_bp.route("/<report_type>/excel", methods=["GET"])
@permission_required("accounting.view")
def export_excel(report_type):
    try:
        from openpyxl import Workbook
    except ImportError:
        flash("مكتبة Excel غير مثبتة", "error")
        return redirect(url_for("reports.report", report_type=report_type))

    wb = Workbook()
    ws = wb.active
    ws.title = REPORT_NAMES.get(report_type, "Report")[:31]

    if report_type == "sales":
        pagination = ReportService.sales(request.args, per_page=100000)
        ws.append(["رقم الفاتورة", "العميل", "المخزن", "الحالة", "الإجمالي", "التاريخ"])
        for invoice, customer, warehouse in pagination.items:
            ws.append([invoice.reference, customer.name, warehouse.name, invoice.status, float(invoice.total_amount), invoice.created_at.isoformat()])
    elif report_type == "purchases":
        pagination = ReportService.purchases(request.args, per_page=100000)
        ws.append(["رقم الفاتورة", "المورد", "المخزن", "الحالة", "الإجمالي", "التاريخ"])
        for invoice, supplier, warehouse in pagination.items:
            ws.append([invoice.reference, supplier.name, warehouse.name, invoice.status, float(invoice.total_amount), invoice.created_at.isoformat()])
    elif report_type == "expenses":
        pagination = ReportService.expenses(request.args, per_page=100000)
        ws.append(["المرجع", "التصنيف", "الإجمالي", "الحالة", "التاريخ"])
        for expense in pagination.items:
            ws.append([expense.reference, expense.category.name if expense.category else "", float(expense.total_amount), expense.status, expense.expense_date.isoformat()])
    else:
        ws.append(["التقرير", "البيانات"])
        ws.append([REPORT_NAMES.get(report_type, report_type), "استخدم تقرير الشاشة للطباعة أو تصدير النوع التفصيلي"])

    from io import BytesIO
    output = BytesIO()
    wb.save(output)
    output.seek(0)
    return Response(output.getvalue(), mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers={"Content-Disposition": f"attachment; filename={report_type}-report.xlsx"})
