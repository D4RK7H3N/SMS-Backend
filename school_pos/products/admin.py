from django.contrib import admin
from django.utils.html import format_html
from .models import Product


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "price", "stock", "colored_tuition_type")
    list_filter = ("tuition_type",)
    search_fields = ("name",)

    def colored_tuition_type(self, obj):
        """Show tuition_type with colors in admin list view."""
        colors = {
            "quarter": "blue",
            "semester": "green",
            "other": "gray",
        }
        color = colors.get(obj.tuition_type, "black")
        return format_html(
            '<span style="color: {}; font-weight: bold;">{}</span>',
            color,
            obj.get_tuition_type_display(),
        )

    colored_tuition_type.short_description = "Tuition Type"
