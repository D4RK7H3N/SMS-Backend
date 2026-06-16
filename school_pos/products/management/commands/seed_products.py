from django.core.management.base import BaseCommand
from products.models import Product

class Command(BaseCommand):
    help = "Seed initial products"

    def handle(self, *args, **kwargs):
        products = [
            {"name": "Senior High Tuition - Grade 11", "category": "tuition_shs", "price": 15000},
            {"name": "Senior High Tuition - Grade 12", "category": "tuition_shs", "price": 16000},
            {"name": "College Tuition - 1st Year", "category": "tuition_college", "price": 20000},
            {"name": "College Tuition - 2nd Year", "category": "tuition_college", "price": 21000},
            {"name": "Uniform - SHS Male", "category": "uniform", "price": 500, "stock": 100},
            {"name": "Uniform - SHS Female", "category": "uniform", "price": 500, "stock": 100},
            {"name": "College Uniform", "category": "uniform", "price": 600, "stock": 80},
            {"name": "ID Card", "category": "id_card", "price": 100, "stock": 200},
            {"name": "ID Lace", "category": "id_lace", "price": 50, "stock": 300},
        ]

        for p in products:
            Product.objects.get_or_create(**p)

        self.stdout.write(self.style.SUCCESS("Products seeded successfully!"))
