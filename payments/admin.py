from django.contrib import admin

from .models import Fund, Payment, PaymentEvent, Refund


@admin.register(Fund)
class FundAdmin(admin.ModelAdmin):
    list_display = ('title', 'kind', 'status', 'goal', 'author')
    list_filter = ('status', 'kind')
    search_fields = ('title',)
    raw_id_fields = ('animal', 'shelter', 'author', 'reviewed_by')


class ReadOnly(admin.ModelAdmin):
    """Платежи меняет только платёжная система."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Payment)
class PaymentAdmin(ReadOnly):
    list_display = ('id', 'title', 'amount', 'status', 'provider', 'created_at')
    list_filter = ('status', 'provider')


admin.site.register([PaymentEvent, Refund], ReadOnly)
