from django.db import models
from django.utils import timezone


class Payment(models.Model):
    PAYMENT_METHODS = [
        ('Cash', 'Cash'),
        ('Card', 'Credit/Debit Card'),
        ('GCash', 'GCash'),
        ('Bank Transfer', 'Bank Transfer'),
        ('Check', 'Check'),
    ]
    
    PAYMENT_STATUS = [
        ('pending', 'Pending'),
        ('completed', 'Completed'),
        ('failed', 'Failed'),
        ('refunded', 'Refunded'),
    ]
    
    # USE STRING REFERENCES - NO IMPORTS
    sale = models.ForeignKey(
        'sales.Sale',
        on_delete=models.CASCADE,
        related_name='payments',
        null=True,
        blank=True
    )
    student = models.ForeignKey(
        'students.Student',
        on_delete=models.CASCADE,
        related_name='payments',
        null=True,
        blank=True
    )
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    payment_method = models.CharField(max_length=50, choices=PAYMENT_METHODS, default='Cash')
    payment_type = models.CharField(
        max_length=50,
        blank=True,
        null=True,
        help_text="Type: Miscellaneous, Laboratory, Assessment, Other"
    )
    reference_number = models.CharField(max_length=100, blank=True, null=True)
    gcash_number = models.CharField(max_length=20, blank=True, null=True)
    status = models.CharField(max_length=20, choices=PAYMENT_STATUS, default='completed')
    payer_name = models.CharField(max_length=200, blank=True, null=True)
    payer_contact = models.CharField(max_length=50, blank=True, null=True)
    is_walk_in = models.BooleanField(default=False)
    remarks = models.TextField(blank=True, null=True)
    date = models.DateTimeField(auto_now_add=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-date']
        indexes = [
            models.Index(fields=['status', '-date']),
            models.Index(fields=['student']),
        ]

    def __str__(self):
        if self.student:
            return f"Payment #{self.id} - {self.student} - ₱{self.amount:,.2f}"
        elif self.sale:
            return f"Payment #{self.id} - Sale #{self.sale.id} - ₱{self.amount:,.2f}"
        return f"Payment #{self.id} - ₱{self.amount:,.2f}"