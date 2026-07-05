import io
import json
import random
from datetime import datetime, date, timedelta
from decimal import Decimal

from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.utils import timezone
from django.db.models import Sum, Count, Q, F
from django.http import HttpResponse, JsonResponse

from reportlab.lib.pagesizes import A4, letter
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch, cm
from reportlab.platypus import (SimpleDocTemplate, Table, TableStyle,
                                  Paragraph, Spacer, PageBreak, HRFlowable)
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT

from .models import Product, Sale, Category, PREDEFINED_PRODUCTS


# ─────────────────────────────────────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────────────────────────────────────

def get_dashboard_stats():
    today = timezone.now().date()
    total_products = Product.objects.count()
    total_sales = Sale.objects.aggregate(total=Sum('total_amount'))['total'] or Decimal('0')
    low_stock = Product.objects.filter(quantity__lte=F('low_stock_threshold')).count()
    expired = Product.objects.filter(expiry_date__lt=today).count()
    expiring_soon = Product.objects.filter(
        expiry_date__gte=today,
        expiry_date__lte=today + timedelta(days=30)
    ).count()
    total_profit = Sale.objects.aggregate(total=Sum('profit'))['total'] or Decimal('0')
    return {
        'total_products': total_products,
        'total_sales': total_sales,
        'low_stock': low_stock,
        'expired': expired,
        'expiring_soon': expiring_soon,
        'total_profit': total_profit,
    }


def build_pdf_header(story, title, styles):
    title_style = ParagraphStyle('CustomTitle', parent=styles['Title'],
                                  fontSize=18, textColor=colors.HexColor('#2E7D32'),
                                  spaceAfter=6, alignment=TA_CENTER)
    subtitle_style = ParagraphStyle('Subtitle', parent=styles['Normal'],
                                     fontSize=10, textColor=colors.grey,
                                     alignment=TA_CENTER, spaceAfter=12)
    story.append(Paragraph("🌾 AgriInventory Management System", title_style))
    story.append(Paragraph(title, ParagraphStyle('STitle', parent=styles['Heading1'],
                                                  fontSize=14, alignment=TA_CENTER,
                                                  textColor=colors.HexColor('#1B5E20'),
                                                  spaceAfter=4)))
    story.append(Paragraph(f"Generated on: {datetime.now().strftime('%d %B %Y, %I:%M %p')}",
                            subtitle_style))
    story.append(HRFlowable(width="100%", thickness=2, color=colors.HexColor('#4CAF50')))
    story.append(Spacer(1, 12))


def make_table_style(header_color=None):
    if header_color is None:
        header_color = colors.HexColor('#388E3C')
    return TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), header_color),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, 0), 10),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#F1F8E9')]),
        ('FONTSIZE', (0, 1), (-1, -1), 9),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
    ])


# ─────────────────────────────────────────────────────────────────────────────
# DASHBOARD
# ─────────────────────────────────────────────────────────────────────────────

@login_required
def dashboard(request):
    stats = get_dashboard_stats()
    today = timezone.now().date()

    # Chart data: last 7 days sales
    sales_labels = []
    sales_data = []
    for i in range(6, -1, -1):
        d = today - timedelta(days=i)
        label = d.strftime('%d %b')
        total = Sale.objects.filter(sale_date__date=d).aggregate(
            t=Sum('total_amount'))['t'] or 0
        sales_labels.append(label)
        sales_data.append(float(total))

    # Category-wise stock
    cat_labels = []
    cat_data = []
    for cat in Category:
        count = Product.objects.filter(category=cat).aggregate(
            t=Sum('quantity'))['t'] or 0
        if count > 0:
            cat_labels.append(cat.label)
            cat_data.append(float(count))

    low_stock_products = Product.objects.filter(
        quantity__lte=F('low_stock_threshold')).order_by('quantity')[:5]
    expiring_products = Product.objects.filter(
        expiry_date__gte=today,
        expiry_date__lte=today + timedelta(days=30)
    ).order_by('expiry_date')[:5]
    expired_products = Product.objects.filter(expiry_date__lt=today)[:5]
    recent_sales = Sale.objects.select_related('product').order_by('-sale_date')[:5]

    context = {
        **stats,
        'sales_labels': json.dumps(sales_labels),
        'sales_data': json.dumps(sales_data),
        'cat_labels': json.dumps(cat_labels),
        'cat_data': json.dumps(cat_data),
        'low_stock_products': low_stock_products,
        'expiring_products': expiring_products,
        'expired_products': expired_products,
        'recent_sales': recent_sales,
    }
    return render(request, 'inventory/dashboard.html', context)


# ─────────────────────────────────────────────────────────────────────────────
# PRODUCT MANAGEMENT
# ─────────────────────────────────────────────────────────────────────────────

@login_required
def product_list(request):
    products = Product.objects.all()
    query = request.GET.get('q', '')
    category = request.GET.get('category', '')

    if query:
        products = products.filter(name__icontains=query)
    if category:
        products = products.filter(category=category)

    today = timezone.now().date()
    context = {
        'products': products,
        'categories': Category.choices,
        'query': query,
        'selected_category': category,
        'today': today,
        'predefined': PREDEFINED_PRODUCTS,
    }
    return render(request, 'inventory/product_list.html', context)


@login_required
def add_product(request):
    if request.method == 'POST':
        name = request.POST.get('name', '').strip()
        category = request.POST.get('category', '')
        quantity = request.POST.get('quantity', 0)
        price = request.POST.get('price', 0)
        cost_price = request.POST.get('cost_price', 0)
        expiry_date = request.POST.get('expiry_date') or None
        low_stock_threshold = request.POST.get('low_stock_threshold', 10)

        if not name or not category:
            messages.error(request, 'Name and Category are required.')
            return redirect('add_product')

        existing = Product.objects.filter(name__iexact=name).first()
        if existing:
            # Update stock
            existing.quantity = Decimal(str(existing.quantity)) + Decimal(str(quantity))
            existing.price = Decimal(str(price))
            existing.cost_price = Decimal(str(cost_price))
            if expiry_date:
                existing.expiry_date = expiry_date
            existing.save()
            messages.success(request, f'Stock updated for "{name}". New qty: {existing.quantity}')
        else:
            Product.objects.create(
                name=name,
                category=category,
                quantity=Decimal(str(quantity)),
                price=Decimal(str(price)),
                cost_price=Decimal(str(cost_price)),
                expiry_date=expiry_date,
                low_stock_threshold=Decimal(str(low_stock_threshold)),
            )
            messages.success(request, f'Product "{name}" added successfully.')
        return redirect('product_list')

    context = {
        'categories': Category.choices,
        'predefined': PREDEFINED_PRODUCTS,
    }
    return render(request, 'inventory/add_product.html', context)


@login_required
def edit_product(request, pk):
    product = get_object_or_404(Product, pk=pk)
    if request.method == 'POST':
        product.name = request.POST.get('name', product.name).strip()
        product.category = request.POST.get('category', product.category)
        product.quantity = Decimal(str(request.POST.get('quantity', product.quantity)))
        product.price = Decimal(str(request.POST.get('price', product.price)))
        product.cost_price = Decimal(str(request.POST.get('cost_price', product.cost_price)))
        expiry_date = request.POST.get('expiry_date')
        product.expiry_date = expiry_date if expiry_date else None
        product.low_stock_threshold = Decimal(str(request.POST.get('low_stock_threshold', 10)))
        product.save()
        messages.success(request, f'Product "{product.name}" updated successfully.')
        return redirect('product_list')

    context = {'product': product, 'categories': Category.choices}
    return render(request, 'inventory/edit_product.html', context)


@login_required
def delete_product(request, pk):
    product = get_object_or_404(Product, pk=pk)
    if request.method == 'POST':
        name = product.name
        product.delete()
        messages.success(request, f'Product "{name}" deleted.')
        return redirect('product_list')
    return render(request, 'inventory/confirm_delete.html', {'product': product})


# ─────────────────────────────────────────────────────────────────────────────
# SALES
# ─────────────────────────────────────────────────────────────────────────────

@login_required
def sell_product(request, pk=None):
    products = Product.objects.filter(quantity__gt=0)
    selected_product = None
    if pk:
        selected_product = get_object_or_404(Product, pk=pk)

    if request.method == 'POST':
        product_id = request.POST.get('product_id')
        qty = request.POST.get('quantity')
        customer_name = request.POST.get('customer_name', 'Walk-in Customer')
        notes = request.POST.get('notes', '')

        product = get_object_or_404(Product, pk=product_id)
        qty = Decimal(str(qty))

        if qty <= 0:
            messages.error(request, 'Quantity must be greater than 0.')
            return redirect('sell_product')

        if qty > product.quantity:
            messages.error(request, f'Insufficient stock! Available: {product.quantity}')
            return redirect('sell_product')

        # Create sale
        invoice_num = f"INV-{timezone.now().strftime('%Y%m%d')}-{random.randint(1000, 9999)}"
        while Sale.objects.filter(invoice_number=invoice_num).exists():
            invoice_num = f"INV-{timezone.now().strftime('%Y%m%d')}-{random.randint(1000, 9999)}"

        sale = Sale.objects.create(
            product=product,
            quantity_sold=qty,
            sale_price=product.price,
            cost_price=product.cost_price,
            invoice_number=invoice_num,
            customer_name=customer_name,
            notes=notes,
        )

        # Deduct stock
        product.quantity -= qty
        product.save()

        messages.success(request, f'Sale recorded! Invoice: {invoice_num}')
        return redirect('invoice_detail', pk=sale.pk)

    context = {
        'products': products,
        'selected_product': selected_product,
    }
    return render(request, 'inventory/sell_product.html', context)


@login_required
def sales_list(request):
    sales = Sale.objects.select_related('product').all()
    date_from = request.GET.get('date_from', '')
    date_to = request.GET.get('date_to', '')
    query = request.GET.get('q', '')

    if date_from:
        sales = sales.filter(sale_date__date__gte=date_from)
    if date_to:
        sales = sales.filter(sale_date__date__lte=date_to)
    if query:
        sales = sales.filter(
            Q(product__name__icontains=query) |
            Q(invoice_number__icontains=query) |
            Q(customer_name__icontains=query)
        )

    total_revenue = sales.aggregate(t=Sum('total_amount'))['t'] or 0
    total_profit = sales.aggregate(t=Sum('profit'))['t'] or 0

    context = {
        'sales': sales,
        'date_from': date_from,
        'date_to': date_to,
        'query': query,
        'total_revenue': total_revenue,
        'total_profit': total_profit,
    }
    return render(request, 'inventory/sales_list.html', context)


@login_required
def invoice_detail(request, pk):
    sale = get_object_or_404(Sale, pk=pk)
    return render(request, 'inventory/invoice.html', {'sale': sale})


@login_required
def invoice_pdf(request, pk):
    sale = get_object_or_404(Sale, pk=pk)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, rightMargin=2*cm, leftMargin=2*cm,
                             topMargin=2*cm, bottomMargin=2*cm)
    styles = getSampleStyleSheet()
    story = []

    # Header
    green = colors.HexColor('#2E7D32')
    title_style = ParagraphStyle('T', fontSize=20, textColor=green, alignment=TA_CENTER, fontName='Helvetica-Bold')
    story.append(Paragraph("🌾 AgriInventory Management System", title_style))
    story.append(Spacer(1, 6))
    story.append(HRFlowable(width="100%", thickness=2, color=green))
    story.append(Spacer(1, 6))
    story.append(Paragraph("INVOICE", ParagraphStyle('INV', fontSize=16, alignment=TA_CENTER,
                                                      fontName='Helvetica-Bold', textColor=colors.HexColor('#1B5E20'))))
    story.append(Spacer(1, 12))

    # Invoice info
    info_data = [
        ['Invoice No:', sale.invoice_number, 'Date:', sale.sale_date.strftime('%d-%m-%Y')],
        ['Customer:', sale.customer_name, 'Time:', sale.sale_date.strftime('%I:%M %p')],
    ]
    info_table = Table(info_data, colWidths=[3*cm, 7*cm, 3*cm, 5*cm])
    info_table.setStyle(TableStyle([
        ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
        ('FONTNAME', (2, 0), (2, -1), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, -1), 10),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
    ]))
    story.append(info_table)
    story.append(Spacer(1, 12))

    # Items
    data = [['#', 'Product', 'Category', 'Qty', 'Unit Price', 'Total']]
    data.append([
        '1',
        sale.product.name,
        sale.product.category,
        str(sale.quantity_sold),
        f'Rs. {sale.sale_price:.2f}',
        f'Rs. {sale.total_amount:.2f}',
    ])

    t = Table(data, colWidths=[1*cm, 6*cm, 3.5*cm, 2*cm, 3.5*cm, 3.5*cm])
    t.setStyle(make_table_style())
    story.append(t)
    story.append(Spacer(1, 12))

    # Totals
    profit_color = colors.HexColor('#2E7D32') if sale.profit >= 0 else colors.red
    totals_data = [
        ['', '', '', '', 'Subtotal:', f'Rs. {sale.total_amount:.2f}'],
        ['', '', '', '', 'Cost:', f'Rs. {(sale.cost_price * sale.quantity_sold):.2f}'],
        ['', '', '', '', 'Profit:', f'Rs. {sale.profit:.2f}'],
    ]
    t2 = Table(totals_data, colWidths=[1*cm, 6*cm, 3.5*cm, 2*cm, 3.5*cm, 3.5*cm])
    t2.setStyle(TableStyle([
        ('FONTNAME', (4, 0), (4, -1), 'Helvetica-Bold'),
        ('FONTNAME', (5, -1), (5, -1), 'Helvetica-Bold'),
        ('ALIGN', (4, 0), (-1, -1), 'RIGHT'),
        ('LINEABOVE', (4, 0), (5, 0), 1, colors.grey),
        ('LINEBELOW', (4, -1), (5, -1), 2, green),
    ]))
    story.append(t2)

    if sale.notes:
        story.append(Spacer(1, 12))
        story.append(Paragraph(f"<b>Notes:</b> {sale.notes}", styles['Normal']))

    story.append(Spacer(1, 24))
    story.append(Paragraph("Thank you for your business!", ParagraphStyle(
        'Thanks', alignment=TA_CENTER, fontSize=11, textColor=green, fontName='Helvetica-Bold')))
    story.append(Spacer(1, 6))
    story.append(HRFlowable(width="100%", thickness=1, color=colors.grey))
    story.append(Paragraph("AgriInventory System | Powered by Django",
                            ParagraphStyle('Footer', alignment=TA_CENTER, fontSize=8, textColor=colors.grey)))

    doc.build(story)
    buf.seek(0)
    response = HttpResponse(buf, content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="Invoice_{sale.invoice_number}.pdf"'
    return response


# ─────────────────────────────────────────────────────────────────────────────
# PROFIT & LOSS
# ─────────────────────────────────────────────────────────────────────────────

@login_required
def profit_loss(request):
    sales = Sale.objects.select_related('product').all()
    date_from = request.GET.get('date_from', '')
    date_to = request.GET.get('date_to', '')

    if date_from:
        sales = sales.filter(sale_date__date__gte=date_from)
    if date_to:
        sales = sales.filter(sale_date__date__lte=date_to)

    total_revenue = sales.aggregate(t=Sum('total_amount'))['t'] or Decimal('0')
    total_cost = sales.aggregate(t=Sum(F('cost_price') * F('quantity_sold')))['t'] or Decimal('0')
    total_profit = sales.aggregate(t=Sum('profit'))['t'] or Decimal('0')

    # Monthly data for chart (last 6 months)
    today = timezone.now().date()
    months = []
    revenue_data = []
    profit_data = []
    for i in range(5, -1, -1):
        m_date = today.replace(day=1) - timedelta(days=i * 28)
        label = m_date.strftime('%b %Y')
        month_sales = Sale.objects.filter(
            sale_date__year=m_date.year,
            sale_date__month=m_date.month
        )
        rev = float(month_sales.aggregate(t=Sum('total_amount'))['t'] or 0)
        prof = float(month_sales.aggregate(t=Sum('profit'))['t'] or 0)
        months.append(label)
        revenue_data.append(rev)
        profit_data.append(prof)

    # Category-wise P&L
    cat_data = []
    for cat in Category:
        cat_sales = sales.filter(product__category=cat)
        rev = cat_sales.aggregate(t=Sum('total_amount'))['t'] or Decimal('0')
        prof = cat_sales.aggregate(t=Sum('profit'))['t'] or Decimal('0')
        if rev > 0:
            cat_data.append({'category': cat.label, 'revenue': rev, 'profit': prof})

    context = {
        'total_revenue': total_revenue,
        'total_cost': total_cost,
        'total_profit': total_profit,
        'date_from': date_from,
        'date_to': date_to,
        'months': json.dumps(months),
        'revenue_data': json.dumps(revenue_data),
        'profit_data': json.dumps(profit_data),
        'cat_data': cat_data,
        'sales': sales,
    }
    return render(request, 'inventory/profit_loss.html', context)


# ─────────────────────────────────────────────────────────────────────────────
# REPORTS
# ─────────────────────────────────────────────────────────────────────────────

@login_required
def reports(request):
    today = timezone.now().date()

    # Category report
    cat_report = []
    for cat in Category:
        products = Product.objects.filter(category=cat)
        total_qty = products.aggregate(t=Sum('quantity'))['t'] or 0
        total_val = sum(p.quantity * p.price for p in products)
        sales_count = Sale.objects.filter(product__category=cat).aggregate(
            t=Sum('quantity_sold'))['t'] or 0
        cat_report.append({
            'category': cat.label,
            'product_count': products.count(),
            'total_qty': total_qty,
            'total_value': total_val,
            'sales_count': sales_count,
        })

    # Most sold
    most_sold = Sale.objects.values('product__name', 'product__category').annotate(
        total_sold=Sum('quantity_sold'),
        total_revenue=Sum('total_amount'),
        total_profit=Sum('profit'),
    ).order_by('-total_sold')[:10]

    # Least sold (products with sales)
    least_sold = Sale.objects.values('product__name', 'product__category').annotate(
        total_sold=Sum('quantity_sold'),
        total_revenue=Sum('total_amount'),
    ).order_by('total_sold')[:10]

    # Expired products
    expired = Product.objects.filter(expiry_date__lt=today)

    # Low stock
    low_stock = Product.objects.filter(quantity__lte=F('low_stock_threshold'))

    # Date-wise sales (last 30 days)
    date_sales = []
    for i in range(29, -1, -1):
        d = today - timedelta(days=i)
        day_sales = Sale.objects.filter(sale_date__date=d)
        count = day_sales.count()
        if count > 0:
            rev = day_sales.aggregate(t=Sum('total_amount'))['t'] or 0
            prof = day_sales.aggregate(t=Sum('profit'))['t'] or 0
            date_sales.append({
                'date': d,
                'count': count,
                'revenue': rev,
                'profit': prof,
            })

    context = {
        'cat_report': cat_report,
        'most_sold': most_sold,
        'least_sold': least_sold,
        'expired': expired,
        'low_stock': low_stock,
        'date_sales': date_sales,
        'today': today,
    }
    return render(request, 'inventory/reports.html', context)


def _generate_all_reports_pdf(buf=None):
    if buf is None:
        buf = io.BytesIO()

    today = timezone.now().date()
    doc = SimpleDocTemplate(buf, pagesize=A4, rightMargin=1.5*cm, leftMargin=1.5*cm,
                             topMargin=2*cm, bottomMargin=2*cm)
    styles = getSampleStyleSheet()
    story = []

    def add_section(title_text):
        if story:
            story.append(PageBreak())
        build_pdf_header(story, title_text, styles)

    # ---- 1. STOCK REPORT ----
    add_section("Stock Report")
    products = Product.objects.all()
    data = [['#', 'Name', 'Category', 'Quantity', 'Price (Rs.)', 'Expiry', 'Status']]
    for i, p in enumerate(products, 1):
        status = 'OK'
        if p.is_expired:
            status = 'EXPIRED'
        elif p.is_low_stock:
            status = 'LOW STOCK'
        data.append([str(i), p.name, p.category,
                     str(p.quantity), f'{p.price:.2f}',
                     str(p.expiry_date) if p.expiry_date else 'N/A', status])
    if len(data) > 1:
        t = Table(data, colWidths=[1*cm, 5*cm, 3*cm, 2.5*cm, 2.5*cm, 2.5*cm, 2.5*cm])
        t.setStyle(make_table_style())
        story.append(t)
    else:
        story.append(Paragraph("No products found.", styles['Normal']))

    # ---- 2. CATEGORY-WISE REPORT ----
    add_section("Category-wise Report")
    data = [['Category', 'Products', 'Total Qty', 'Total Value (Rs.)', 'Total Sold']]
    for cat in Category:
        prods = Product.objects.filter(category=cat)
        total_qty = prods.aggregate(t=Sum('quantity'))['t'] or 0
        total_val = sum(p.quantity * p.price for p in prods)
        sales_count = Sale.objects.filter(product__category=cat).aggregate(
            t=Sum('quantity_sold'))['t'] or 0
        data.append([cat.label, str(prods.count()), str(total_qty),
                     f'{total_val:.2f}', str(sales_count)])
    t = Table(data, colWidths=[4*cm, 3*cm, 3*cm, 4*cm, 3.5*cm])
    t.setStyle(make_table_style())
    story.append(t)

    # ---- 3. MOST SOLD ----
    add_section("Most Sold Products")
    most_sold = Sale.objects.values('product__name', 'product__category').annotate(
        total_sold=Sum('quantity_sold'), total_revenue=Sum('total_amount'),
        total_profit=Sum('profit')
    ).order_by('-total_sold')[:10]
    data = [['#', 'Product', 'Category', 'Total Sold', 'Revenue (Rs.)', 'Profit (Rs.)']]
    for i, s in enumerate(most_sold, 1):
        data.append([str(i), s['product__name'], s['product__category'],
                     str(s['total_sold']), f"{s['total_revenue']:.2f}", f"{s['total_profit']:.2f}"])
    if len(data) > 1:
        t = Table(data, colWidths=[1*cm, 5*cm, 3*cm, 3*cm, 3.5*cm, 3.5*cm])
        t.setStyle(make_table_style())
        story.append(t)
    else:
        story.append(Paragraph("No sales data found.", styles['Normal']))

    # ---- 4. LEAST SOLD ----
    add_section("Least Sold Products")
    least_sold = Sale.objects.values('product__name', 'product__category').annotate(
        total_sold=Sum('quantity_sold'), total_revenue=Sum('total_amount')
    ).order_by('total_sold')[:10]
    data = [['#', 'Product', 'Category', 'Total Sold', 'Revenue (Rs.)']]
    for i, s in enumerate(least_sold, 1):
        data.append([str(i), s['product__name'], s['product__category'],
                     str(s['total_sold']), f"{s['total_revenue']:.2f}"])
    if len(data) > 1:
        t = Table(data, colWidths=[1*cm, 6*cm, 3.5*cm, 3.5*cm, 4*cm])
        t.setStyle(make_table_style())
        story.append(t)
    else:
        story.append(Paragraph("No sales data found.", styles['Normal']))

    # ---- 5. EXPIRED PRODUCTS ----
    add_section("Expired Products")
    expired = Product.objects.filter(expiry_date__lt=today)
    data = [['#', 'Name', 'Category', 'Quantity', 'Expiry Date', 'Days Expired']]
    for i, p in enumerate(expired, 1):
        days = (today - p.expiry_date).days
        data.append([str(i), p.name, p.category, str(p.quantity),
                     str(p.expiry_date), str(days)])
    if len(data) > 1:
        t = Table(data, colWidths=[1*cm, 5*cm, 3.5*cm, 2.5*cm, 3.5*cm, 3*cm])
        ts = make_table_style()
        ts.add('TEXTCOLOR', (0, 1), (-1, -1), colors.red)
        t.setStyle(ts)
        story.append(t)
    else:
        story.append(Paragraph("No expired products.", styles['Normal']))

    # ---- 6. DATE-WISE SALES ----
    add_section("Date-wise Sales Report (Last 30 Days)")
    data = [['Date', 'No. of Sales', 'Revenue (Rs.)', 'Profit (Rs.)']]
    for i in range(29, -1, -1):
        d = today - timedelta(days=i)
        day_sales = Sale.objects.filter(sale_date__date=d)
        count = day_sales.count()
        if count > 0:
            rev = day_sales.aggregate(t=Sum('total_amount'))['t'] or 0
            prof = day_sales.aggregate(t=Sum('profit'))['t'] or 0
            data.append([str(d), str(count), f'{rev:.2f}', f'{prof:.2f}'])
    if len(data) > 1:
        t = Table(data, colWidths=[4*cm, 4*cm, 5*cm, 5*cm])
        t.setStyle(make_table_style())
        story.append(t)
    else:
        story.append(Paragraph("No sales in last 30 days.", styles['Normal']))

    # ---- 7. PROFIT & LOSS SUMMARY ----
    add_section("Profit & Loss Summary")
    total_revenue = Sale.objects.aggregate(t=Sum('total_amount'))['t'] or Decimal('0')
    total_profit = Sale.objects.aggregate(t=Sum('profit'))['t'] or Decimal('0')
    total_cost = total_revenue - total_profit
    data = [
        ['Metric', 'Amount (Rs.)'],
        ['Total Revenue', f'{total_revenue:.2f}'],
        ['Total Cost', f'{total_cost:.2f}'],
        ['Net Profit/Loss', f'{total_profit:.2f}'],
    ]
    t = Table(data, colWidths=[9*cm, 9*cm])
    ts = make_table_style()
    ts.add('FONTNAME', (0, 1), (-1, -1), 'Helvetica')
    ts.add('FONTSIZE', (0, 1), (-1, -1), 12)
    t.setStyle(ts)
    story.append(t)

    doc.build(story)
    buf.seek(0)
    return buf


@login_required
def download_report_pdf(request, report_type):
    today = timezone.now().date()
    buf = io.BytesIO()

    styles = getSampleStyleSheet()

    def build_single(title, table_data, col_widths, extra_style=None):
        doc = SimpleDocTemplate(buf, pagesize=A4, rightMargin=1.5*cm, leftMargin=1.5*cm,
                                 topMargin=2*cm, bottomMargin=2*cm)
        story = []
        build_pdf_header(story, title, styles)
        if len(table_data) > 1:
            t = Table(table_data, colWidths=col_widths)
            ts = make_table_style()
            if extra_style:
                for s in extra_style:
                    ts.add(*s)
            t.setStyle(ts)
            story.append(t)
        else:
            story.append(Paragraph("No data available.", styles['Normal']))
        doc.build(story)

    if report_type == 'stock':
        products = Product.objects.all()
        data = [['#', 'Name', 'Category', 'Quantity', 'Price', 'Expiry', 'Status']]
        for i, p in enumerate(products, 1):
            status = 'EXPIRED' if p.is_expired else ('LOW STOCK' if p.is_low_stock else 'OK')
            data.append([str(i), p.name, p.category, str(p.quantity),
                         f'Rs.{p.price:.2f}', str(p.expiry_date or 'N/A'), status])
        build_single("Stock Report", data, [1*cm, 4.5*cm, 3*cm, 2.5*cm, 2.5*cm, 2.5*cm, 2.5*cm])
        filename = "stock_report.pdf"

    elif report_type == 'category':
        data = [['Category', 'Products', 'Total Qty', 'Total Value', 'Total Sold']]
        for cat in Category:
            prods = Product.objects.filter(category=cat)
            total_qty = prods.aggregate(t=Sum('quantity'))['t'] or 0
            total_val = sum(p.quantity * p.price for p in prods)
            sales_count = Sale.objects.filter(product__category=cat).aggregate(
                t=Sum('quantity_sold'))['t'] or 0
            data.append([cat.label, str(prods.count()), str(total_qty),
                         f'Rs.{total_val:.2f}', str(sales_count)])
        build_single("Category-wise Report", data, [4*cm, 3*cm, 3*cm, 4*cm, 3.5*cm])
        filename = "category_report.pdf"

    elif report_type == 'most_sold':
        most_sold = Sale.objects.values('product__name', 'product__category').annotate(
            total_sold=Sum('quantity_sold'), total_revenue=Sum('total_amount'),
            total_profit=Sum('profit')
        ).order_by('-total_sold')[:20]
        data = [['#', 'Product', 'Category', 'Total Sold', 'Revenue', 'Profit']]
        for i, s in enumerate(most_sold, 1):
            data.append([str(i), s['product__name'], s['product__category'],
                         str(s['total_sold']), f"Rs.{s['total_revenue']:.2f}",
                         f"Rs.{s['total_profit']:.2f}"])
        build_single("Most Sold Products", data, [1*cm, 5*cm, 3*cm, 2.5*cm, 3.5*cm, 3.5*cm])
        filename = "most_sold_report.pdf"

    elif report_type == 'least_sold':
        least_sold = Sale.objects.values('product__name', 'product__category').annotate(
            total_sold=Sum('quantity_sold'), total_revenue=Sum('total_amount')
        ).order_by('total_sold')[:20]
        data = [['#', 'Product', 'Category', 'Total Sold', 'Revenue']]
        for i, s in enumerate(least_sold, 1):
            data.append([str(i), s['product__name'], s['product__category'],
                         str(s['total_sold']), f"Rs.{s['total_revenue']:.2f}"])
        build_single("Least Sold Products", data, [1*cm, 6*cm, 3.5*cm, 3.5*cm, 4*cm])
        filename = "least_sold_report.pdf"

    elif report_type == 'expired':
        expired = Product.objects.filter(expiry_date__lt=today)
        data = [['#', 'Name', 'Category', 'Quantity', 'Expiry Date', 'Days Expired']]
        for i, p in enumerate(expired, 1):
            days = (today - p.expiry_date).days
            data.append([str(i), p.name, p.category, str(p.quantity),
                         str(p.expiry_date), str(days)])
        build_single("Expired Products Report", data,
                     [1*cm, 5*cm, 3.5*cm, 2.5*cm, 3.5*cm, 3*cm],
                     extra_style=[('TEXTCOLOR', (0, 1), (-1, -1), colors.red)])
        filename = "expired_report.pdf"

    elif report_type == 'date_sales':
        data = [['Date', 'No. of Sales', 'Revenue', 'Profit']]
        for i in range(29, -1, -1):
            d = today - timedelta(days=i)
            day_sales = Sale.objects.filter(sale_date__date=d)
            count = day_sales.count()
            if count > 0:
                rev = day_sales.aggregate(t=Sum('total_amount'))['t'] or 0
                prof = day_sales.aggregate(t=Sum('profit'))['t'] or 0
                data.append([str(d), str(count), f'Rs.{rev:.2f}', f'Rs.{prof:.2f}'])
        build_single("Date-wise Sales Report", data, [4*cm, 4*cm, 5*cm, 5*cm])
        filename = "date_sales_report.pdf"

    elif report_type == 'profit_loss':
        total_revenue = Sale.objects.aggregate(t=Sum('total_amount'))['t'] or Decimal('0')
        total_profit = Sale.objects.aggregate(t=Sum('profit'))['t'] or Decimal('0')
        total_cost = total_revenue - total_profit
        data = [
            ['Metric', 'Amount (Rs.)'],
            ['Total Revenue', f'{total_revenue:.2f}'],
            ['Total Cost', f'{total_cost:.2f}'],
            ['Net Profit/Loss', f'{total_profit:.2f}'],
        ]
        build_single("Profit & Loss Report", data, [9*cm, 9*cm])
        filename = "profit_loss_report.pdf"

    elif report_type == 'all':
        buf = _generate_all_reports_pdf()
        response = HttpResponse(buf, content_type='application/pdf')
        response['Content-Disposition'] = 'attachment; filename="All_Reports.pdf"'
        return response
    else:
        return HttpResponse("Invalid report type", status=400)

    buf.seek(0)
    response = HttpResponse(buf, content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


# ─────────────────────────────────────────────────────────────────────────────
# AJAX helper
# ─────────────────────────────────────────────────────────────────────────────

@login_required
def get_product_info(request, pk):
    product = get_object_or_404(Product, pk=pk)
    return JsonResponse({
        'name': product.name,
        'category': product.category,
        'quantity': str(product.quantity),
        'price': str(product.price),
        'cost_price': str(product.cost_price),
        'is_expired': product.is_expired,
    })


# ─────────────────────────────────────────────────────────────────────────────
# AUTH VIEWS
# ─────────────────────────────────────────────────────────────────────────────

def login_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard')
    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')
        user = authenticate(request, username=username, password=password)
        if user is not None:
            login(request, user)
            next_url = request.POST.get('next') or request.GET.get('next') or 'dashboard'
            return redirect(next_url)
        else:
            messages.error(request, 'Invalid username or password. Please try again.')
    next_url = request.GET.get('next', '')
    return render(request, 'inventory/login.html', {'next': next_url})


def logout_view(request):
    logout(request)
    messages.success(request, 'You have been signed out successfully.')
    return redirect('login')
