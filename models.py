from django.db import models
from django.utils import timezone


class Category(models.TextChoices):
    SEED = 'Seed', 'Seed'
    FERTILIZER = 'Fertilizer', 'Fertilizer'
    TOOL = 'Tool', 'Tool'


PREDEFINED_PRODUCTS = [
    # Seeds
    ('Wheat Seeds', 'Seed'),
    ('Rice Seeds', 'Seed'),
    ('Maize Seeds', 'Seed'),
    ('Soybean Seeds', 'Seed'),
    ('Cotton Seeds', 'Seed'),
    ('Sunflower Seeds', 'Seed'),
    ('Mustard Seeds', 'Seed'),
    ('Barley Seeds', 'Seed'),
    # Fertilizers
    ('Urea Fertilizer', 'Fertilizer'),
    ('DAP Fertilizer', 'Fertilizer'),
    ('NPK Fertilizer', 'Fertilizer'),
    ('Potash Fertilizer', 'Fertilizer'),
    ('Organic Compost', 'Fertilizer'),
    ('Calcium Nitrate', 'Fertilizer'),
    ('Zinc Sulfate', 'Fertilizer'),
    # Tools
    ('Hand Trowel', 'Tool'),
    ('Garden Hoe', 'Tool'),
    ('Pruning Shears', 'Tool'),
    ('Watering Can', 'Tool'),
    ('Sprayer Pump', 'Tool'),
    ('Sickle', 'Tool'),
    ('Spade', 'Tool'),
    ('Rake', 'Tool'),
]


class Product(models.Model):
    name = models.CharField(max_length=200, unique=True)
    category = models.CharField(max_length=20, choices=Category.choices)
    quantity = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    cost_price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    expiry_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    low_stock_threshold = models.DecimalField(max_digits=10, decimal_places=2, default=10)

    def __str__(self):
        return f"{self.name} ({self.category})"

    @property
    def is_low_stock(self):
        return self.quantity <= self.low_stock_threshold

    @property
    def is_expired(self):
        if self.expiry_date:
            return self.expiry_date < timezone.now().date()
        return False

    @property
    def is_expiring_soon(self):
        if self.expiry_date:
            delta = self.expiry_date - timezone.now().date()
            return 0 <= delta.days <= 30
        return False

    class Meta:
        ordering = ['name']


class Sale(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='sales')
    quantity_sold = models.DecimalField(max_digits=10, decimal_places=2)
    sale_price = models.DecimalField(max_digits=10, decimal_places=2)
    cost_price = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total_amount = models.DecimalField(max_digits=10, decimal_places=2)
    profit = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    sale_date = models.DateTimeField(default=timezone.now)
    invoice_number = models.CharField(max_length=50, unique=True)
    customer_name = models.CharField(max_length=200, blank=True, default='Walk-in Customer')
    notes = models.TextField(blank=True)

    def __str__(self):
        return f"Sale #{self.invoice_number} - {self.product.name}"

    def save(self, *args, **kwargs):
        self.total_amount = self.quantity_sold * self.sale_price
        self.profit = (self.sale_price - self.cost_price) * self.quantity_sold
        if not self.invoice_number:
            import random
            self.invoice_number = f"INV-{timezone.now().strftime('%Y%m%d')}-{random.randint(1000, 9999)}"
        super().save(*args, **kwargs)

    class Meta:
        ordering = ['-sale_date']
