from django.core.management.base import BaseCommand
from products.models import Product

class Command(BaseCommand):
    help = "Seed tuition products (quarterly & semester)"

    def handle(self, *args, **options):
        tuition_products = [
            # Senior High Quarterly
            {"name": "Senior High Tuition - Quarter 1", "price": 2500, "tuition_type": "quarter"},
            {"name": "Senior High Tuition - Quarter 2", "price": 2500, "tuition_type": "quarter"},
            {"name": "Senior High Tuition - Quarter 3", "price": 2500, "tuition_type": "quarter"},
            {"name": "Senior High Tuition - Quarter 4", "price": 2500, "tuition_type": "quarter"},

            # College Semestral
            {"name": "College Tuition - 1st Semester", "price": 12000, "tuition_type": "semester"},
            {"name": "College Tuition - 2nd Semester", "price": 12000, "tuition_type": "semester"},
        ]

        for t in tuition_products:
            obj, created = Product.objects.get_or_create(
                name=t["name"],
                defaults={"price": t["price"], "stock": None, "tuition_type": t["tuition_type"]}
            )
            if created:
                self.stdout.write(self.style.SUCCESS(f"Created: {t['name']}"))
            else:
                self.stdout.write(self.style.WARNING(f"Already exists: {t['name']}"))
