from django.db import models

class Product(models.Model):
    name = models.CharField(max_length=200)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    stock = models.IntegerField(null=True, blank=True)  # null = no stock tracking
    tuition_type = models.CharField(
        max_length=20,
        choices=[("quarter", "Quarter"), ("semester", "Semester"), ("other", "Other")],
        default="other"
    )

    def __str__(self):
        return self.name
