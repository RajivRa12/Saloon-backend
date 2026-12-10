from django import forms
from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.forms import UserCreationForm
from django.utils import timezone
from django.utils.crypto import get_random_string
from django.utils.html import format_html
from .storage import (
    get_store_photo_slots,
    save_store_photo_file,
    sync_store_public_photos,
)
from .models import (
    User, Brand, Store, Business,
    PlatformSettings, Coupon,
    ServiceCategory, Service, StaffAvailability,
    Appointment, AppointmentItem,
    Invoice, Payment,
    MembershipTier, CustomerMembership,
    PurchaseOrder, PurchaseOrderItem, StaffIncentive,
    InternalUser, City, Zone, Plan, AccessCode, AccessCodeRedemption,
    StoreGroup, StoreStatusHistory, KycDocument, KycDocStatus, Outlet,
    BankSettlementAccount,
    ServiceCategoryPhase1, CanonicalService, StoreService, StoreServiceOutletOverride,
    Professional, ProfessionalSkill, Resource, ProfessionalShift, ProfessionalTimeOff,
    Booking, AppointmentSlot, CommissionRule, CommissionAccrual, CreditNote,
    MembershipPlan, Membership, PackagePlan, Package, Campaign, CampaignSend,
    GlobalCustomer, CustomerStoreLink, CustomerConsent, CustomerMergeLog,
    AuditLog, ImpersonationSession,
    Vendor, Product, Room, Shift, Attendance, LeaveRequest, MarketingCampaign, DailyRegister,
    Payroll, ServiceProduct, StockMovement,
    ProfessionalAccount, ProfessionalPortfolio, ProfessionalCertification,
    PayoutDestination, ProfessionalTip,
    ProfessionalReview, ReviewResponse, ReputationAggregate, ReputationConsent,
    PlatformSubscriptionPlan, StoreSubscription, PlatformInvoice,
    PlatformCommissionLedger, AdCampaign, PaymentGatewayRevenue,
    InsurancePartner, MarketplaceProduct, TrainingCourse,
    StorePublicProfile, CityMarketplaceFlag, OnlinePayment, QueueEntry, SlotHold, CustomerFavourite,
)
admin.site.site_header = "NearByMe Master Admin Panel (Phase 1 | v2)"
admin.site.site_title = "NearByMe Master Admin"
admin.site.index_title = "Platform Operations & Governance Portal"


def _fmt_paise(val):
    if val is None:
        return "—"
    return f"₹{val / 100:,.2f}"
class CustomUserCreationForm(UserCreationForm):
    password1 = forms.CharField(
        label="Password",
        strip=False,
        required=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text="Enter a password for this email account, or leave blank to auto-generate a secure temporary password.",
    )
    password2 = forms.CharField(
        label="Password confirmation",
        strip=False,
        required=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text="Enter the same password as before, for verification.",
    )

    class Meta:
        model = User
        fields = ("email", "first_name", "last_name", "role", "brand", "store", "outlet")

    def clean(self):
        cleaned_data = super().clean()
        p1 = cleaned_data.get("password1")
        p2 = cleaned_data.get("password2")
        if not p1 and not p2:
            generated = get_random_string(12)
            cleaned_data["password1"] = generated
            cleaned_data["password2"] = generated
            self._generated_password = generated
        else:
            self._generated_password = None
        return cleaned_data


class CustomUserAdmin(UserAdmin):
    model = User
    add_form = CustomUserCreationForm
    fieldsets = (
        (None, {'fields': ('email', 'password')}),
        ('Personal info', {'fields': ('first_name', 'last_name', 'phone')}),
        ('Salon/Spa Context', {'fields': ('role', 'brand', 'store', 'outlet')}),
        ('Permissions', {'fields': ('is_active', 'is_staff', 'is_superuser', 'groups', 'user_permissions')}),
        ('Important dates', {'fields': ('last_login', 'date_joined')}),
    )
    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': ('email', 'password1', 'password2', 'first_name', 'last_name', 'role', 'brand', 'store', 'outlet'),
        }),
    )
    list_display = ('email', 'first_name', 'last_name', 'role', 'brand', 'store', 'outlet', 'is_active', 'is_staff')
    list_filter = ('role', 'is_staff', 'is_superuser', 'is_active', 'brand', 'store', 'outlet')
    search_fields = ('email', 'first_name', 'last_name')
    ordering = ('email',)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        gen_pw = getattr(form, "_generated_password", None)
        if gen_pw and not change:
            messages.info(
                request,
                f"Auto-generated temporary password for {obj.email}: {gen_pw} (share securely with the user).",
            )
@admin.register(Business)
class BusinessAdmin(admin.ModelAdmin):
    list_display = ('name', 'business_type', 'email', 'phone', 'city', 'state', 'status', 'created_at')
    list_filter = ('status', 'business_type', 'country', 'state')
    search_fields = ('name', 'email', 'phone', 'city')
    ordering = ('-created_at',)
@admin.register(Brand)
class BrandAdmin(admin.ModelAdmin):
    list_display = ('name', 'business', 'status', 'created_at')
    list_filter = ('status', 'business')
    search_fields = ('name', 'business__name')
    ordering = ('-created_at',)
class StorePhotoSlotsFormMixin(forms.ModelForm):
    """Reusable 5-photo upload + URL slots with live previews for StoreAdmin and OutletAdmin."""

    about = forms.CharField(
        widget=forms.Textarea(attrs={'rows': 3}),
        required=False,
        label="About (Description)",
        help_text="Tell customers about your salon, ambiance, specialties, and experience.",
    )
    cover_image_url = forms.CharField(
        max_length=500,
        required=False,
        label="Photo 1 URL (Cover Photo)",
        help_text="Main store cover photo URL (populated automatically when you upload Photo 1).",
    )
    photo_1_file = forms.ImageField(
        required=False,
        label="Upload Photo 1 (Cover)",
        help_text="Upload an image file directly or provide an image URL below.",
    )
    photo_2_url = forms.CharField(max_length=500, required=False, label="Photo 2 URL")
    photo_2_file = forms.ImageField(required=False, label="Upload Photo 2")
    photo_3_url = forms.CharField(max_length=500, required=False, label="Photo 3 URL")
    photo_3_file = forms.ImageField(required=False, label="Upload Photo 3")
    photo_4_url = forms.CharField(max_length=500, required=False, label="Photo 4 URL")
    photo_4_file = forms.ImageField(required=False, label="Upload Photo 4")
    photo_5_url = forms.CharField(max_length=500, required=False, label="Photo 5 URL")
    photo_5_file = forms.ImageField(required=False, label="Upload Photo 5")

    _PHOTO_FIELD_PAIRS = (
        ('cover_image_url', 'photo_1_file'),
        ('photo_2_url', 'photo_2_file'),
        ('photo_3_url', 'photo_3_file'),
        ('photo_4_url', 'photo_4_file'),
        ('photo_5_url', 'photo_5_file'),
    )

    def _init_photo_fields(self, store):
        if not store:
            return
        profile = getattr(store, 'public_profile', None)
        if profile and 'about' in self.fields:
            self.fields['about'].initial = profile.about
        slots = get_store_photo_slots(store)
        for idx, (url_field, _file_field) in enumerate(self._PHOTO_FIELD_PAIRS):
            val = slots[idx] if idx < len(slots) else ""
            self.fields[url_field].initial = val
            if val:
                self.fields[url_field].help_text = format_html(
                    '<img src="{}" style="max-height:68px;max-width:120px;object-fit:cover;border-radius:4px;border:1px solid #ddd;margin-top:4px;" />',
                    val,
                )

    def _save_photo_slots(self, store):
        if not store:
            return
        collected = []
        for url_field, file_field in self._PHOTO_FIELD_PAIRS:
            uploaded = self.cleaned_data.get(file_field)
            if uploaded:
                collected.append(save_store_photo_file(uploaded, store.name))
            else:
                val = (self.cleaned_data.get(url_field) or '').strip()
                if val:
                    collected.append(val)
        profile = sync_store_public_photos(store, collected)
        if 'about' in self.cleaned_data:
            profile.about = self.cleaned_data.get('about') or ""
            profile.save(update_fields=['about'])


class StoreAdminForm(StorePhotoSlotsFormMixin):
    store_group = forms.ModelChoiceField(
        queryset=StoreGroup.objects.all(),
        required=False,
        label="Store Group",
        help_text="Select your Store Group here (e.g. 'The New Look Men’s Saloon Group') to automatically link it."
    )

    class Meta:
        model = Store
        exclude = ('business', 'brand')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            if self.instance.outlet and self.instance.outlet.store_group:
                self.fields['store_group'].initial = self.instance.outlet.store_group
            self._init_photo_fields(self.instance)

    def save(self, commit=True):
        instance = super().save(commit=False)
        selected_group = self.cleaned_data.get('store_group')
        if selected_group:
            if not instance.outlet or instance.outlet.store_group != selected_group:
                city = City.objects.filter(name__iexact='Bengaluru').first() or City.objects.first()
                zone = Zone.objects.filter(city=city).first() if city else None
                outlet, _ = Outlet.objects.get_or_create(
                    store_group=selected_group,
                    name=instance.name,
                    defaults={
                        'city': city,
                        'zone': zone,
                        'address_line': instance.address or 'City Center',
                        'pincode': '560001',
                        'phone': instance.contact_number or '+919876543210',
                        'status': 'active',
                        'opening_time': '09:00:00',
                        'closing_time': '21:00:00',
                    }
                )
                instance.outlet = outlet
        if commit:
            instance.save()
            self.save_m2m()
            self._save_photo_slots(instance)
        return instance

@admin.register(Store)
class StoreAdmin(admin.ModelAdmin):
    form = StoreAdminForm
    fieldsets = (
        ('Store Information', {
            'fields': ('name', 'store_group', 'outlet', 'contact_number', 'address', 'about', 'status', 'working_hours', 'is_premium_listing')
        }),
        ('Store Photos (Up to 5 Images)', {
            'fields': (
                ('photo_1_file', 'cover_image_url'),
                ('photo_2_file', 'photo_2_url'),
                ('photo_3_file', 'photo_3_url'),
                ('photo_4_file', 'photo_4_url'),
                ('photo_5_file', 'photo_5_url'),
            )
        }),
    )
    list_display = ('name', 'get_store_group', 'contact_number', 'photo_summary', 'city_from_address', 'status', 'is_premium_listing', 'created_at')
    list_filter = ('status', 'is_premium_listing', 'currency', 'timezone')
    list_editable = ('is_premium_listing',)
    search_fields = ('name', 'email', 'contact_number', 'address')
    ordering = ('-created_at',)

    def get_store_group(self, obj):
        return obj.outlet.store_group.name if obj.outlet and obj.outlet.store_group else "—"
    get_store_group.short_description = 'Store Group'

    def photo_summary(self, obj):
        urls = [u for u in get_store_photo_slots(obj) if u]
        if not urls:
            return "0 / 5"
        return format_html(
            '<span style="display:inline-flex;align-items:center;gap:6px;"><img src="{}" style="width:28px;height:28px;object-fit:cover;border-radius:4px;border:1px solid #ddd;" /> {} / 5</span>',
            urls[0],
            len(urls),
        )
    photo_summary.short_description = 'Photos'

    def city_from_address(self, obj):
        return obj.address[:30] + '...' if len(obj.address) > 30 else obj.address
    city_from_address.short_description = 'Address'
@admin.register(StorePublicProfile)
class StorePublicProfileAdmin(admin.ModelAdmin):
    list_display = ('store', 'slug', 'is_microsite_live', 'marketplace_public', 'created_at')
    list_filter = ('is_microsite_live', 'marketplace_public')
    list_editable = ('is_microsite_live', 'marketplace_public')
    search_fields = ('store__name', 'slug', 'custom_domain')
    autocomplete_fields = ('store',)
    ordering = ('-created_at',)
@admin.register(CityMarketplaceFlag)
class CityMarketplaceFlagAdmin(admin.ModelAdmin):
    list_display = ('city', 'is_public', 'min_store_threshold', 'enabled_at')
    list_filter = ('is_public',)
    list_editable = ('is_public', 'min_store_threshold')
    search_fields = ('city__name',)
    def save_model(self, request, obj, form, change):
        if obj.is_public and not obj.enabled_at:
            obj.enabled_at = timezone.now()
        super().save_model(request, obj, form, change)
@admin.register(QueueEntry)
class QueueEntryAdmin(admin.ModelAdmin):
    list_display = ('__str__', 'outlet', 'status', 'checked_in_at', 'called_at', 'started_at', 'completed_at')
    list_filter = ('status', 'outlet')
    search_fields = ('guest_name', 'guest_phone', 'customer__name', 'customer__phone_e164')
    autocomplete_fields = ('outlet', 'customer', 'store_service')
    readonly_fields = ('id', 'checked_in_at')
    ordering = ('-checked_in_at',)
@admin.register(SlotHold)
class SlotHoldAdmin(admin.ModelAdmin):
    list_display = ('store_service', 'professional', 'slot_start', 'slot_end', 'status', 'expires_at', 'customer', 'created_at')
    list_filter = ('status', 'outlet')
    list_editable = ('status',)
    search_fields = ('session_token', 'customer__name', 'customer__phone_e164', 'store_service__name')
    autocomplete_fields = ('outlet', 'store_service', 'professional', 'customer')
    readonly_fields = ('id', 'created_at')
    ordering = ('-created_at',)
@admin.register(OnlinePayment)
class OnlinePaymentAdmin(admin.ModelAdmin):
    list_display = ('gateway_order_id', 'store_service', 'payment_type', 'amount_display', 'total_amount_display', 'status', 'booking', 'customer', 'confirmed_at', 'created_at')
    list_filter = ('status', 'gateway')
    search_fields = ('gateway_order_id', 'gateway_payment_id', 'customer__name', 'customer__phone_e164')
    autocomplete_fields = ('store_service', 'booking', 'customer')
    readonly_fields = ('id', 'confirmed_at', 'created_at', 'updated_at')
    ordering = ('-created_at',)

    @admin.display(description="Amount (₹)", ordering="amount_paise")
    def amount_display(self, obj):
        return _fmt_paise(obj.amount_paise)

    @admin.display(description="Total (₹)", ordering="total_amount_paise")
    def total_amount_display(self, obj):
        return _fmt_paise(obj.total_amount_paise)
# PlatformSubscriptionPlan, PlatformInvoice, PlatformCommissionLedger removed from admin panel per Issue cleanup
@admin.register(StoreSubscription)
class StoreSubscriptionAdmin(admin.ModelAdmin):
    list_display = ('store', 'plan', 'status', 'current_period_end', 'stripe_subscription_id', 'created_at')
    list_filter = ('status', 'plan')
    list_editable = ('status',)
    search_fields = ('store__name', 'stripe_customer_id', 'stripe_subscription_id')
    autocomplete_fields = ('store',)
    ordering = ('-created_at',)
@admin.register(AdCampaign)
class AdCampaignAdmin(admin.ModelAdmin):
    list_display = ('title', 'store', 'placement', 'status', 'start_date', 'end_date', 'budget_display', 'created_at')
    list_filter = ('placement', 'status')
    list_editable = ('status',)
    search_fields = ('title', 'store__name')
    autocomplete_fields = ('store',)
    ordering = ('-created_at',)

    @admin.display(description="Budget (₹)", ordering="budget_paise")
    def budget_display(self, obj):
        return _fmt_paise(obj.budget_paise)
@admin.register(PaymentGatewayRevenue)
class PaymentGatewayRevenueAdmin(admin.ModelAdmin):
    list_display = ('gateway', 'period_month', 'store', 'gross_volume_display', 'gateway_fee_display', 'net_revenue_display', 'created_at')
    list_filter = ('gateway',)
    search_fields = ('store__name', 'period_month', 'notes')
    autocomplete_fields = ('store',)
    ordering = ('-created_at',)

    @admin.display(description="Gross Volume (₹)", ordering="gross_volume_paise")
    def gross_volume_display(self, obj):
        return _fmt_paise(obj.gross_volume_paise)

    @admin.display(description="Gateway Fee (₹)", ordering="gateway_fee_paise")
    def gateway_fee_display(self, obj):
        return _fmt_paise(obj.gateway_fee_paise)

    @admin.display(description="Net Revenue (₹)", ordering="net_revenue_paise")
    def net_revenue_display(self, obj):
        return _fmt_paise(obj.net_revenue_paise)
# InsurancePartner, MarketplaceProduct, TrainingCourse removed from admin panel per Issue cleanup
@admin.register(PlatformSettings)
class PlatformSettingsAdmin(admin.ModelAdmin):
    list_display = ('platform_name', 'support_email', 'default_currency', 'gst_percentage', 'maintenance_mode')
    def has_add_permission(self, request):
        return not PlatformSettings.objects.exists()
    def has_delete_permission(self, request, obj=None):
        return False
@admin.register(Coupon)
class CouponAdmin(admin.ModelAdmin):
    list_display = ('code', 'discount_type', 'discount_value', 'start_date', 'end_date', 'usage_limit', 'used_count', 'is_active')
    list_filter = ('is_active', 'discount_type')
    search_fields = ('code',)
    ordering = ('-created_at',)
admin.site.register(User, CustomUserAdmin)
class ServiceCategoryAdminForm(forms.ModelForm):
    class Meta:
        model = ServiceCategory
        fields = '__all__'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.pk and 'business' in self.fields:
            first_biz = Business.objects.first()
            if first_biz:
                self.initial['business'] = first_biz

@admin.register(ServiceCategory)
class ServiceCategoryAdmin(admin.ModelAdmin):
    form = ServiceCategoryAdminForm
    list_display = ('name', 'business', 'is_active', 'created_at')
    list_filter = ('is_active', 'business')
    search_fields = ('name',)

class ServiceAdminForm(forms.ModelForm):
    class Meta:
        model = Service
        fields = ('category', 'store_group', 'duration_minutes', 'price', 'is_home_service_available', 'is_premium_listing', 'is_active')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['category'].queryset = ServiceCategory.objects.all()
        seen_names = set()
        unique_choices = [('', '---------')]
        for cat in ServiceCategory.objects.filter(is_active=True).order_by('name'):
            if cat.name not in seen_names:
                unique_choices.append((cat.id, cat.name))
                seen_names.add(cat.name)
        if self.instance and self.instance.pk and self.instance.category:
            if self.instance.category.name not in seen_names:
                unique_choices.append((self.instance.category.id, self.instance.category.name))
        self.fields['category'].choices = unique_choices

        self.fields['store_group'].queryset = StoreGroup.objects.all().order_by('name')
        self.fields['store_group'].label = "Store group"
        self.fields['store_group'].help_text = "Select which Store Group offers this service"

        if self.instance and self.instance.pk and not self.instance.store_group:
            if self.instance.category and self.instance.category.business:
                sg = StoreGroup.objects.filter(name=self.instance.category.business.name).first()
                if not sg:
                    store = Store.objects.filter(business=self.instance.category.business).first()
                    if store and store.outlet and store.outlet.store_group:
                        sg = store.outlet.store_group
                if sg:
                    self.initial['store_group'] = sg
        elif not self.instance.pk:
            first_sg = StoreGroup.objects.filter(status='active').first() or StoreGroup.objects.first()
            if first_sg:
                self.initial['store_group'] = first_sg

    def save(self, commit=True):
        instance = super().save(commit=False)
        if not instance.name and instance.category:
            instance.name = instance.category.name
        if commit:
            instance.save()
            self.save_m2m()
        return instance

@admin.register(Service)
class ServiceAdmin(admin.ModelAdmin):
    form = ServiceAdminForm
    list_display = ('name', 'category', 'store_group', 'price', 'duration_minutes', 'is_active')
    list_filter = ('is_active', 'store_group', 'category')
    search_fields = ('name', 'store_group__name', 'category__name')
    fields = ('category', 'store_group', 'duration_minutes', 'price', 'is_home_service_available', 'is_premium_listing', 'is_active')
@admin.register(StaffAvailability)
class StaffAvailabilityAdmin(admin.ModelAdmin):
    list_display = ('staff', 'day_of_week', 'start_time', 'end_time', 'is_available')
    list_filter = ('day_of_week', 'is_available', 'staff__store')
# Legacy Appointments (Old Archive) and Appointment items removed from admin panel per Issue cleanup
@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = ('invoice_number', 'store', 'outlet', 'grand_total_display', 'status', 'finalised_at', 'created_at')
    list_filter = ('status', 'store', 'outlet', 'created_at')
    search_fields = ('invoice_number', 'customer__email')
    readonly_fields = ('finalised_at',)

    @admin.display(description="Grand Total (₹)", ordering="grand_total_paise")
    def grand_total_display(self, obj):
        return _fmt_paise(obj.grand_total_paise)
@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ('invoice', 'method', 'amount_display', 'created_at')
    list_filter = ('method',)

    @admin.display(description="Amount (₹)", ordering="amount_paise")
    def amount_display(self, obj):
        return _fmt_paise(obj.amount_paise)
@admin.register(MembershipTier)
class MembershipTierAdmin(admin.ModelAdmin):
    list_display = ('name', 'tier_type', 'store', 'price', 'discount_percentage', 'duration_days', 'is_active', 'created_at')
    list_filter = ('tier_type', 'store', 'is_active')
    search_fields = ('name', 'store__name')
    ordering = ('-created_at',)
@admin.register(CustomerMembership)
class CustomerMembershipAdmin(admin.ModelAdmin):
    list_display = ('customer', 'tier', 'start_date', 'end_date', 'is_active')
    list_filter = ('tier__store', 'is_active')
    search_fields = ('customer__email', 'customer__first_name')
# Purchase orders removed from admin panel per Issue cleanup
@admin.register(StaffIncentive)
class StaffIncentiveAdmin(admin.ModelAdmin):
    list_display = ('title', 'staff', 'store', 'outlet', 'amount', 'is_paid_out', 'created_at')
    list_filter = ('is_paid_out', 'store', 'outlet')
    search_fields = ('title', 'staff__email')
@admin.register(InternalUser)
class InternalUserAdmin(admin.ModelAdmin):
    list_display = ('email', 'name', 'phone', 'role', 'is_active', 'last_login_at')
    list_filter = ('role', 'is_active')
    search_fields = ('name', 'email', 'phone')
    readonly_fields = ('deleted_at',)
@admin.register(City)
class CityAdmin(admin.ModelAdmin):
    list_display = ('name', 'state', 'is_active')
    list_filter = ('state', 'is_active')
    search_fields = ('name',)
@admin.register(Zone)
class ZoneAdmin(admin.ModelAdmin):
    list_display = ('name', 'city', 'is_active')
    list_filter = ('city', 'is_active')
    search_fields = ('name', 'city__name')
@admin.register(Plan)
class PlanAdmin(admin.ModelAdmin):
    list_display = ('name', 'price_display', 'billing_period', 'outlet_limit', 'professional_limit', 'is_active')
    list_filter = ('is_active', 'billing_period')
    search_fields = ('name',)
    readonly_fields = ('deleted_at',)

    @admin.display(description="Price (₹)", ordering="price_paise")
    def price_display(self, obj):
        return _fmt_paise(obj.price_paise)
@admin.register(AccessCode)
class AccessCodeAdmin(admin.ModelAdmin):
    list_display = ('code', 'plan', 'duration_days', 'max_redemptions', 'redemption_count', 'status', 'expires_at')
    list_filter = ('status', 'plan')
    search_fields = ('code', 'issued_by')
    readonly_fields = ('deleted_at',)
@admin.register(AccessCodeRedemption)
class AccessCodeRedemptionAdmin(admin.ModelAdmin):
    list_display = ('access_code', 'store_group', 'redeemed_at', 'term_start', 'term_end')
    search_fields = ('store_group__name', 'access_code__code')
    def has_add_permission(self, request):
        return False
    def has_change_permission(self, request, obj=None):
        return False
@admin.register(StoreGroup)
class StoreGroupAdmin(admin.ModelAdmin):
    list_display = ('name', 'business_type', 'status', 'owner_name', 'owner_phone', 'created_at')
    list_filter = ('status', 'business_type')
    search_fields = ('name', 'owner_name', 'owner_phone')
    readonly_fields = ('id', 'created_at', 'deleted_at')
    fields = (
        'name',
        'owner_name',
        'owner_phone',
        'owner_email',
        'business_type',
        'status',
        'gstin',
        'pan',
        'plan',
        'access_code',
    )
@admin.register(StoreStatusHistory)
class StoreStatusHistoryAdmin(admin.ModelAdmin):
    list_display = ('store_group', 'from_status', 'to_status', 'changed_by', 'changed_by_type', 'created_at')
    list_filter = ('to_status', 'changed_by_type')
    search_fields = ('store_group__name', 'reason')
    def has_add_permission(self, request):
        return False
    def has_change_permission(self, request, obj=None):
        return False
class OutletBookingInline(admin.TabularInline):
    model = Booking
    fields = ('booking_code', 'customer', 'status', 'source', 'booking_start', 'booking_end')
    readonly_fields = ('booking_code', 'customer', 'status', 'source', 'booking_start', 'booking_end')
    extra = 0
    max_num = 0
    verbose_name = "Customer Booking"
    verbose_name_plural = "Customer Bookings (Live & Previous Bookings)"
    show_change_link = True
    can_delete = False
    def get_queryset(self, request):
        return super().get_queryset(request).order_by('-booking_start')
    def has_add_permission(self, request, obj=None):
        return False
    def has_change_permission(self, request, obj=None):
        return False
    def has_delete_permission(self, request, obj=None):
        return False

class OutletAppointmentInline(admin.TabularInline):
    model = Appointment
    fields = ('customer', 'start_time', 'end_time', 'status')
    readonly_fields = ('customer', 'start_time', 'end_time', 'status')
    extra = 0
    max_num = 0
    verbose_name = "Recent Appointment"
    verbose_name_plural = "Recent Appointments (Branch Preview — Read Only)"
    show_change_link = True
    can_delete = False
    def get_queryset(self, request):
        return super().get_queryset(request).order_by('-start_time')
    def has_add_permission(self, request, obj=None):
        return False
    def has_change_permission(self, request, obj=None):
        return False
    def has_delete_permission(self, request, obj=None):
        return False
class OutletInvoiceInline(admin.TabularInline):
    model = Invoice
    fields = ('invoice_number', 'customer', 'grand_total_paise', 'status', 'created_at')
    readonly_fields = ('invoice_number', 'customer', 'grand_total_paise', 'status', 'created_at')
    extra = 0
    max_num = 0
    verbose_name = "Recent POS Invoice"
    verbose_name_plural = "Recent POS Customer Invoices (Branch Preview — Read Only)"
    show_change_link = True
    can_delete = False
    def get_queryset(self, request):
        return super().get_queryset(request).order_by('-created_at')
    def has_add_permission(self, request, obj=None):
        return False
    def has_change_permission(self, request, obj=None):
        return False
    def has_delete_permission(self, request, obj=None):
        return False
class OutletStaffInline(admin.TabularInline):
    model = User
    fields = ('email', 'role', 'phone', 'is_active')
    readonly_fields = ('email', 'role', 'phone', 'is_active')
    extra = 0
    max_num = 0
    verbose_name = "Assigned Staff / User"
    verbose_name_plural = "Assigned Staff Members & Receptionists (Branch Preview — Read Only)"
    show_change_link = True
    can_delete = False
    def has_add_permission(self, request, obj=None): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False
class OutletPurchaseOrderInline(admin.TabularInline):
    model = PurchaseOrder
    fields = ('vendor', 'status', 'order_date', 'total_amount')
    readonly_fields = ('vendor', 'status', 'order_date', 'total_amount')
    extra = 0
    max_num = 0
    verbose_name = "Purchase Order"
    verbose_name_plural = "Recent Stock Purchase Orders (Branch Preview — Read Only)"
    show_change_link = True
    can_delete = False
    def get_queryset(self, request): return super().get_queryset(request).order_by('-order_date')
    def has_add_permission(self, request, obj=None): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False
class OutletIncentiveInline(admin.TabularInline):
    model = StaffIncentive
    fields = ('title', 'staff', 'amount', 'is_paid_out', 'created_at')
    readonly_fields = ('title', 'staff', 'amount', 'is_paid_out', 'created_at')
    extra = 0
    max_num = 0
    verbose_name = "Staff Incentive / Bonus"
    verbose_name_plural = "Recent Staff Incentives & Bonuses (Branch Preview — Read Only)"
    show_change_link = True
    can_delete = False
    def get_queryset(self, request): return super().get_queryset(request).order_by('-created_at')
    def has_add_permission(self, request, obj=None): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False
class OutletProductInline(admin.TabularInline):
    model = Product
    fields = ('name', 'sku', 'retail_price', 'stock_quantity')
    readonly_fields = ('name', 'sku', 'retail_price', 'stock_quantity')
    extra = 0; max_num = 0; show_change_link = True; can_delete = False
    verbose_name = "Inventory Product"
    verbose_name_plural = "Store Inventory Products (Branch Preview — Read Only)"
    def has_add_permission(self, request, obj=None): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False
class OutletVendorInline(admin.TabularInline):
    model = Vendor
    fields = ('name', 'contact_person', 'phone')
    readonly_fields = ('name', 'contact_person', 'phone')
    extra = 0; max_num = 0; show_change_link = True; can_delete = False
    verbose_name = "Vendor / Supplier"
    verbose_name_plural = "Store Vendors & Suppliers (Branch Preview — Read Only)"
    def has_add_permission(self, request, obj=None): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False
class OutletRoomInline(admin.TabularInline):
    model = Room
    fields = ('name', 'is_active')
    readonly_fields = ('name', 'is_active')
    extra = 0; max_num = 0; show_change_link = True; can_delete = False
    verbose_name = "Salon Room"
    verbose_name_plural = "Treatment & Salon Rooms (Branch Preview — Read Only)"
    def has_add_permission(self, request, obj=None): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False
class OutletShiftInline(admin.TabularInline):
    model = Shift
    fields = ('staff', 'date', 'start_time', 'end_time')
    readonly_fields = ('staff', 'date', 'start_time', 'end_time')
    extra = 0; max_num = 0; show_change_link = True; can_delete = False
    verbose_name = "Staff Shift"
    verbose_name_plural = "Staff Shifts & Schedules (Branch Preview — Read Only)"
    def get_queryset(self, request): return super().get_queryset(request).order_by('-date')
    def has_add_permission(self, request, obj=None): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False
class OutletAttendanceInline(admin.TabularInline):
    model = Attendance
    fields = ('staff', 'date', 'clock_in', 'clock_out', 'status')
    readonly_fields = ('staff', 'date', 'clock_in', 'clock_out', 'status')
    extra = 0; max_num = 0; show_change_link = True; can_delete = False
    verbose_name = "Attendance Log"
    verbose_name_plural = "Staff Daily Attendance Logs (Branch Preview — Read Only)"
    def get_queryset(self, request): return super().get_queryset(request).order_by('-date')
    def has_add_permission(self, request, obj=None): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False
class OutletLeaveRequestInline(admin.TabularInline):
    model = LeaveRequest
    fields = ('staff', 'start_date', 'end_date', 'status')
    readonly_fields = ('staff', 'start_date', 'end_date', 'status')
    extra = 0; max_num = 0; show_change_link = True; can_delete = False
    verbose_name = "Leave Request"
    verbose_name_plural = "Staff Leave Requests (Branch Preview — Read Only)"
    def get_queryset(self, request): return super().get_queryset(request).order_by('-start_date')
    def has_add_permission(self, request, obj=None): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False
class OutletPayrollInline(admin.TabularInline):
    model = Payroll
    fields = ('staff', 'month_year', 'total_payout', 'status')
    readonly_fields = ('staff', 'month_year', 'total_payout', 'status')
    extra = 0; max_num = 0; show_change_link = True; can_delete = False
    verbose_name = "Payroll Record"
    verbose_name_plural = "Staff Payroll Records (Branch Preview — Read Only)"
    def has_add_permission(self, request, obj=None): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False
class OutletDailyRegisterInline(admin.TabularInline):
    model = DailyRegister
    fields = ('date', 'opening_balance', 'total_cash_collected', 'status')
    readonly_fields = ('date', 'opening_balance', 'total_cash_collected', 'status')
    extra = 0; max_num = 0; show_change_link = True; can_delete = False
    verbose_name = "Daily Register"
    verbose_name_plural = "Daily Cash Registers & Till Reports (Branch Preview — Read Only)"
    def get_queryset(self, request): return super().get_queryset(request).order_by('-date')
    def has_add_permission(self, request, obj=None): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False
class OutletCampaignInline(admin.TabularInline):
    model = MarketingCampaign
    fields = ('name', 'channel', 'status', 'sent_at')
    readonly_fields = ('name', 'channel', 'status', 'sent_at')
    extra = 0; max_num = 0; show_change_link = True; can_delete = False
    verbose_name = "Marketing Campaign"
    verbose_name_plural = "Store Marketing Campaigns (Branch Preview — Read Only)"
    def has_add_permission(self, request, obj=None): return False
    def has_change_permission(self, request, obj=None): return False
    def has_delete_permission(self, request, obj=None): return False
class OutletAdminForm(StorePhotoSlotsFormMixin):
    class Meta:
        model = Outlet
        fields = (
            'store_group', 'name', 'address_line', 'city', 'zone',
            'pincode', 'phone', 'opening_time', 'closing_time',
            'status', 'invoice_prefix',
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            linked_store = self.instance.legacy_stores.select_related('public_profile').first()
            self._init_photo_fields(linked_store)


@admin.register(Outlet)
class OutletAdmin(admin.ModelAdmin):
    form = OutletAdminForm
    list_display = ('name', 'store_group', 'city', 'zone', 'photo_summary', 'status', 'created_at')
    list_filter = ('status', 'city')
    search_fields = ('name', 'store_group__name', 'phone')
    readonly_fields = ('id', 'created_at', 'deleted_at')
    fieldsets = (
        ('Outlet Details', {
            'fields': (
                'store_group', 'name', 'address_line', 'city', 'zone',
                'pincode', 'phone', 'opening_time', 'closing_time',
                'status', 'invoice_prefix', 'about',
            )
        }),
        ('Outlet & Store Photos (Up to 5 Images)', {
            'fields': (
                ('photo_1_file', 'cover_image_url'),
                ('photo_2_file', 'photo_2_url'),
                ('photo_3_file', 'photo_3_url'),
                ('photo_4_file', 'photo_4_url'),
                ('photo_5_file', 'photo_5_url'),
            )
        }),
    )

    def photo_summary(self, obj):
        linked_store = obj.legacy_stores.select_related('public_profile').first()
        urls = [u for u in get_store_photo_slots(linked_store) if u]
        if not urls:
            return "0 / 5"
        return format_html(
            '<span style="display:inline-flex;align-items:center;gap:6px;"><img src="{}" style="width:28px;height:28px;object-fit:cover;border-radius:4px;border:1px solid #ddd;" /> {} / 5</span>',
            urls[0],
            len(urls),
        )
    photo_summary.short_description = 'Photos'

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        # Ensure Legacy Business/Brand/Store and StorePublicProfile stay bridged for StoreAdmin & CustomerWeb
        bridged_store = None
        try:
            import uuid
            from django.db.models import Q
            from apps.core.models import Business, Brand, Store, StorePublicProfile
            from django.utils.text import slugify
            target_status = 'ACTIVE' if str(obj.status).lower() == 'active' else 'INACTIVE'
            if not obj.legacy_stores.exists():
                sg = obj.store_group
                raw_email = (getattr(sg, 'owner_email', '') or '').strip()
                biz = Business.objects.filter(
                    Q(name=sg.name) | (Q(email=raw_email) if raw_email else Q(pk__isnull=True))
                ).first()
                if not biz:
                    safe_email = raw_email or f"{slugify(sg.name) or 'store'}-{uuid.uuid4().hex[:6]}@nearbyme.local"
                    if Business.objects.filter(email=safe_email).exists():
                        safe_email = f"{slugify(sg.name) or 'store'}-{uuid.uuid4().hex[:6]}@nearbyme.local"
                    biz = Business.objects.create(
                        name=sg.name,
                        business_type=getattr(sg, 'business_type', 'SALON') or 'SALON',
                        email=safe_email,
                        phone=getattr(sg, 'owner_phone', '') or '',
                        city=obj.city.name if obj.city else 'Bengaluru',
                        state=obj.city.state if obj.city else 'Karnataka',
                        status='ACTIVE',
                    )
                brand, _ = Brand.objects.get_or_create(
                    business=biz,
                    name=sg.name,
                    defaults={'status': 'ACTIVE'},
                )
                bridged_store = Store.objects.create(
                    business=biz,
                    brand=brand,
                    outlet=obj,
                    name=obj.name,
                    contact_number=obj.phone or '',
                    address=obj.address_line or '',
                    status=target_status,
                )
                base_slug = slugify(obj.name) or f"store-{bridged_store.id}"
                slug = base_slug
                if StorePublicProfile.objects.filter(slug=slug).exists():
                    slug = f"{base_slug}-{bridged_store.id}"
                StorePublicProfile.objects.get_or_create(
                    store=bridged_store,
                    defaults={'slug': slug, 'is_microsite_live': True, 'marketplace_public': False},
                )
            else:
                obj.legacy_stores.update(
                    name=obj.name,
                    contact_number=obj.phone or '',
                    address=obj.address_line or '',
                    status=target_status,
                )
                bridged_store = obj.legacy_stores.first()
        except Exception as exc:
            try:
                messages.warning(request, f"Note: Legacy Store auto-bridge failed ({exc}).")
            except Exception:
                pass
        if bridged_store and form and hasattr(form, '_save_photo_slots'):
            form._save_photo_slots(bridged_store)

    inlines = [
        OutletBookingInline, OutletStaffInline, OutletAppointmentInline, OutletInvoiceInline,
        OutletProductInline, OutletVendorInline, OutletPurchaseOrderInline,
        OutletRoomInline, OutletShiftInline,
        OutletAttendanceInline, OutletLeaveRequestInline, OutletPayrollInline,
        OutletIncentiveInline, OutletDailyRegisterInline, OutletCampaignInline
    ]
# Master Service Categories and Canonical services removed from admin panel per Issue cleanup
@admin.register(StoreService)
class StoreServiceAdmin(admin.ModelAdmin):
    list_display = ('name', 'store_group', 'canonical_service', 'default_price_display', 'deposit_percentage', 'duration_min', 'is_active_in_store', 'marketplace_status', 'submitted_at')
    list_filter = ('marketplace_status', 'is_active_in_store')
    list_editable = ('deposit_percentage',)
    search_fields = ('name', 'store_group__name')
    readonly_fields = ('deleted_at',)

    @admin.display(description="Default Price (₹)", ordering="default_price_paise")
    def default_price_display(self, obj):
        return _fmt_paise(obj.default_price_paise)
# Store service outlet overrides removed from admin panel per Issue cleanup
class ProfessionalSkillInline(admin.TabularInline):
    model = ProfessionalSkill
    extra = 0
class ProfessionalShiftInline(admin.TabularInline):
    model = ProfessionalShift
    extra = 0
class ProfessionalTimeOffInline(admin.TabularInline):
    model = ProfessionalTimeOff
    extra = 0
@admin.register(Professional)
class ProfessionalAdmin(admin.ModelAdmin):
    list_display = ('display_name', 'display_role', 'outlet', 'store_group', 'link_status', 'is_bookable', 'created_at')
    list_filter = ('link_status', 'is_bookable', 'outlet')
    search_fields = ('display_name', 'phone_e164', 'email')
    readonly_fields = ('deleted_at',)
    inlines = [ProfessionalSkillInline, ProfessionalShiftInline, ProfessionalTimeOffInline]

class AppointmentSlotInlineForm(forms.ModelForm):
    class Meta:
        model = AppointmentSlot
        fields = '__all__'

    def clean(self):
        cleaned_data = super().clean()
        slot_start = cleaned_data.get('slot_start')
        slot_end = cleaned_data.get('slot_end')
        professional = cleaned_data.get('professional')
        resource = cleaned_data.get('resource')
        booking = cleaned_data.get('booking')

        if slot_start and slot_end and slot_end <= slot_start:
            raise forms.ValidationError({'slot_end': "Slot end time must be after slot start time."})

        outlet = getattr(booking, 'outlet', None)
        if outlet:
            if professional and professional.outlet_id and professional.outlet_id != outlet.id:
                raise forms.ValidationError({
                    'professional': f"Professional '{professional.display_name}' belongs to outlet '{professional.outlet.name}', but booking is at '{outlet.name}'."
                })
            if resource and resource.outlet_id and resource.outlet_id != outlet.id:
                raise forms.ValidationError({
                    'resource': f"Resource '{resource.name}' belongs to outlet '{resource.outlet.name}', but booking is at '{outlet.name}'."
                })
        return cleaned_data

class AppointmentSlotInline(admin.TabularInline):
    model = AppointmentSlot
    form = AppointmentSlotInlineForm
    extra = 0

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        resolved = request.resolver_match
        if resolved and 'object_id' in resolved.kwargs:
            booking = Booking.objects.filter(pk=resolved.kwargs['object_id']).first()
            if booking and booking.outlet:
                if db_field.name == 'professional':
                    kwargs['queryset'] = Professional.objects.filter(outlet=booking.outlet)
                elif db_field.name == 'resource':
                    kwargs['queryset'] = Resource.objects.filter(outlet=booking.outlet)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

class BookingAdminForm(forms.ModelForm):
    class Meta:
        model = Booking
        fields = '__all__'

    def clean(self):
        cleaned_data = super().clean()
        start = cleaned_data.get('booking_start')
        end = cleaned_data.get('booking_end')
        outlet = cleaned_data.get('outlet')

        # DJ-01: Reject booking end earlier than or equal to start
        if start and end and end <= start:
            self.add_error('booking_end', "Booking end time must be after booking start time.")

        # DJ-02: Check cross-outlet consistency against existing non-cancelled slots
        if self.instance and self.instance.pk and outlet:
            for slot in self.instance.slots.exclude(status='cancelled').select_related('professional', 'resource'):
                if slot.professional and slot.professional.outlet_id and slot.professional.outlet_id != outlet.id:
                    self.add_error(
                        'outlet',
                        f"Cross-outlet conflict: Assigned professional '{slot.professional.display_name}' belongs to outlet '{slot.professional.outlet.name}'. All slots must match booking outlet."
                    )
                if slot.resource and slot.resource.outlet_id and slot.resource.outlet_id != outlet.id:
                    self.add_error(
                        'outlet',
                        f"Cross-outlet conflict: Assigned resource '{slot.resource.name}' belongs to outlet '{slot.resource.outlet.name}'. All slots must match booking outlet."
                    )
        return cleaned_data

@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    form = BookingAdminForm
    list_display = (
        'booking_code', 'outlet', 'customer', 'get_services', 'get_specialist',
        'get_amount', 'status', 'source', 'booking_start'
    )
    list_filter = ('status', 'source', 'outlet', 'booking_start')
    ordering = ('-booking_start',)
    search_fields = ('booking_code', 'id', 'customer__name', 'customer__phone_e164', 'slots__store_service__name', 'slots__professional__display_name')
    readonly_fields = ('booking_code', 'deleted_at', 'cancelled_at')
    inlines = [AppointmentSlotInline]
    actions = ['cancel_bookings']

    @admin.display(description="Services")
    def get_services(self, obj):
        slots = list(obj.slots.select_related('store_service').all())
        if not slots:
            return "—"
        names = [s.store_service.name for s in slots if s.store_service]
        return ", ".join(names) or "—"

    @admin.display(description="Professional")
    def get_specialist(self, obj):
        slots = list(obj.slots.select_related('professional').all())
        profs = [s.professional.display_name for s in slots if s.professional]
        return ", ".join(profs) or "Unassigned"

    @admin.display(description="Total (₹)")
    def get_amount(self, obj):
        paise = sum((s.price_paise or 0) for s in obj.slots.all())
        return f"₹{paise / 100:.2f}"

    def save_model(self, request, obj, form, change):
        if obj.status == 'cancelled':
            if not obj.cancelled_at:
                obj.cancelled_at = timezone.now()
            if not obj.cancellation_reason:
                actor = request.user.get_full_name() or request.user.email
                obj.cancellation_reason = f"Cancelled by {actor} via Django Admin"
        super().save_model(request, obj, form, change)
        if obj.status == 'cancelled':
            obj.slots.filter(status__in=['scheduled', 'started']).update(status='cancelled')

    @admin.action(description="Cancel selected bookings (synchronizes slots & timestamps)")
    def cancel_bookings(self, request, queryset):
        now = timezone.now()
        actor = request.user.get_full_name() or request.user.email
        reason = f"Bulk cancelled by {actor} via Django Admin"
        count = 0
        for booking in queryset:
            booking.status = 'cancelled'
            booking.cancelled_at = now
            booking.cancellation_reason = reason
            booking.save()
            booking.slots.filter(status__in=['scheduled', 'started']).update(status='cancelled')
            count += 1
        self.message_user(request, f"{count} booking(s) and their associated slots have been cancelled.", messages.SUCCESS)

@admin.register(AppointmentSlot)
class AppointmentSlotAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    list_display = (
        'booking', 'store_service', 'professional',
        'slot_start', 'actual_start_time', 'start_variance_display',
        'slot_end', 'actual_end_time', 'end_variance_display',
        'status', 'was_overridden'
    )
    list_filter = ('status', 'was_overridden', 'professional')
    search_fields = ('booking__booking_code', 'booking__id', 'store_service__name', 'professional__display_name', 'override_reason')
    readonly_fields = (
        'actual_start_time', 'actual_end_time', 'start_variance_minutes',
        'end_variance_minutes', 'created_at', 'was_overridden', 'override_reason', 'overridden_by'
    )
    fieldsets = (
        ('Booking & Service', {
            'fields': ('booking', 'store_service', 'professional', 'resource', 'price_paise', 'status')
        }),
        ('Scheduled Time', {
            'fields': ('slot_start', 'slot_end')
        }),
        ('Actual Execution & Variance Audit', {
            'fields': (
                'actual_start_time', 'start_variance_minutes',
                'actual_end_time', 'end_variance_minutes',
                'was_overridden', 'override_reason', 'overridden_by'
            )
        }),
        ('Metadata', {
            'fields': ('created_at',)
        }),
    )

    def _format_variance(self, mins):
        if mins is None:
            return "-"
        if mins == 0:
            return "On time"
        abs_m = abs(mins)
        h = abs_m // 60
        m = abs_m % 60
        if h > 0 and m > 0:
            time_part = f"{h} hr {m} mins"
        elif h > 0:
            time_part = f"{h} hr"
        else:
            time_part = f"{m} mins"
        direction = "delayed" if mins > 0 else "early"
        return f"{time_part} {direction}"

    def start_variance_display(self, obj):
        return self._format_variance(obj.start_variance_minutes)
    start_variance_display.short_description = "Start Var."

    def end_variance_display(self, obj):
        return self._format_variance(obj.end_variance_minutes)
    end_variance_display.short_description = "End Var."
@admin.register(CommissionRule)
class CommissionRuleAdmin(admin.ModelAdmin):
    list_display = ('store_group', 'professional', 'applies_to', 'rate_type', 'rate_value', 'effective_from')
    list_filter = ('applies_to', 'rate_type')
    search_fields = ('store_group__name', 'professional__display_name')
# CommissionAccrual, CreditNote, PackagePlan removed from admin panel per Issue cleanup
@admin.register(Package)
class PackageAdmin(admin.ModelAdmin):
    list_display = ('name', 'customer', 'store_group', 'valid_until')
    search_fields = ('name', 'customer__name', 'customer__phone_e164')
# ServiceProduct, StockMovement removed from admin panel per Issue cleanup
class CampaignSendInline(admin.TabularInline):
    model = CampaignSend
    extra = 0
    readonly_fields = ('customer', 'sent_at', 'opened_at')
@admin.register(Campaign)
class CampaignAdmin(admin.ModelAdmin):
    list_display = ('name', 'store_group', 'channel', 'target_type', 'status', 'sent_at')
    list_filter = ('status', 'channel', 'target_type')
    search_fields = ('name', 'store_group__name')
    readonly_fields = ('deleted_at', 'status', 'sent_at')
    inlines = [CampaignSendInline]
class CustomerBookingInline(admin.TabularInline):
    model = Booking
    fields = ('booking_code', 'outlet', 'status', 'source', 'booking_start', 'booking_end')
    readonly_fields = ('booking_code', 'outlet', 'status', 'source', 'booking_start', 'booking_end')
    extra = 0
    max_num = 0
    verbose_name = "Previous Booking"
    verbose_name_plural = "Previous & Upcoming Customer Bookings"
    show_change_link = True
    can_delete = False
    def get_queryset(self, request):
        return super().get_queryset(request).order_by('-booking_start')
    def has_add_permission(self, request, obj=None):
        return False
    def has_change_permission(self, request, obj=None):
        return False
    def has_delete_permission(self, request, obj=None):
        return False

@admin.register(GlobalCustomer)
class GlobalCustomerAdmin(admin.ModelAdmin):
    list_display = ('name', 'phone_e164', 'status', 'is_global', 'created_at')
    list_filter = ('status', 'is_global')
    search_fields = ('name', 'phone_e164', 'email')
    readonly_fields = ('deleted_at',)
    inlines = [CustomerBookingInline]
# CustomerStoreLink, CustomerConsent, CustomerMergeLog removed from admin panel per Issue cleanup
@admin.register(CustomerFavourite)
class CustomerFavouriteAdmin(admin.ModelAdmin):
    list_display = ('customer', 'store', 'professional_account', 'created_at')
    search_fields = ('customer__name', 'customer__phone_e164', 'store__name')
    autocomplete_fields = ('customer', 'store', 'professional_account')
    ordering = ('-created_at',)
@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ('action', 'actor_type', 'actor_id', 'entity_type', 'entity_id', 'ip_address', 'created_at')
    list_filter = ('actor_type', 'action', 'entity_type')
    search_fields = ('actor_id', 'entity_id', 'action')
    readonly_fields = ('id', 'actor_id', 'actor_type', 'action', 'entity_type', 'entity_id', 'before', 'after', 'ip_address', 'created_at')
    def has_add_permission(self, request):
        return False
    def has_change_permission(self, request, obj=None):
        return False
    def has_delete_permission(self, request, obj=None):
        return False
@admin.register(ImpersonationSession)
class ImpersonationSessionAdmin(admin.ModelAdmin):
    list_display = ('id', 'internal_user_id', 'store_group_id', 'mode', 'reason', 'started_at', 'ended_at')
    list_filter = ('mode',)
    search_fields = ('internal_user_id', 'store_group_id')
original_get_app_list = admin.site.get_app_list
def custom_get_app_list(request, app_label=None):
    app_dict = admin.site._build_app_dict(request)
    if app_label == 'core' and 'core' in app_dict:
        return [{
            'name': 'Core Platform & Operations',
            'app_label': 'core',
            'app_url': '/admin/core/',
            'has_module_perms': True,
            'models': app_dict['core']['models'],
        }]
    groups = {
        '🔒 1. Platform Security & Role Governance': [
            'Users', 'Internal users', 'Impersonation sessions', 'Groups'
        ],
        '🏬 2. Store Groups & Branch Directory': [
            'Store groups', 'Outlets', 'Kyc documents', 'Store status histories', 'Cities', 'Zones',
            'Store public profiles', 'City marketplace flags', 'Store services',
        ],
        '💳 3. Platform Access Plans & Codes': [
            'Plans', 'Access codes', 'Access code redemptions'
        ],
        '📊 4. Store ERP & Daily Branch Operations': [
            'Bookings & Appointments (Master Admin)', 'Appointment slots', 'Invoices', 'Payments', 'Staff incentives',
            'Online payments', 'Queue entries', 'Slot holds',
        ],
        '👥 5. Store Staff & CRM': [
            'Professionals', 'Professional accounts', 'Staff availability', 'Membership tiers', 'Customer memberships', 'Coupons',
            'Global customers', 'Customer favourites',
        ],
        '📜 6. Universal Audit Trail & Governance': [
            'Audit logs', 'Platform Settings'
        ],
        '🏢 7. Legacy Entity Registry': [
            'Businesses', 'Brands', 'Stores', 'Service categories', 'Services'
        ],
        '💰 8. Revenue & Monetization': [
            'Store subscriptions', 'Ad campaigns', 'Payment gateway revenues',
        ],
    }
    new_app_list = []
    all_models = {}
    for app in app_dict.values():
        for model in app['models']:
            all_models[model['name']] = model
    for group_name, model_names in groups.items():
        group_models = []
        for model_name in model_names:
            if model_name in all_models:
                group_models.append(all_models[model_name])
        if group_models:
            safe_label = group_name.encode('ascii', 'ignore').decode().lower().strip()
            safe_label = ''.join(c if c.isalnum() or c == '_' else '_' for c in safe_label)
            new_app_list.append({
                'name': group_name,
                'app_label': safe_label,
                'app_url': '',
                'has_module_perms': True,
                'models': group_models,
            })
    return new_app_list
admin.site.get_app_list = custom_get_app_list
def admin_approve_kyc_docs(modeladmin, request, queryset):
    now = timezone.now()
    updated = 0
    for doc in queryset.exclude(status=KycDocStatus.APPROVED):
        doc.status = KycDocStatus.APPROVED
        doc.reviewed_by = request.user.email
        doc.reviewed_at = now
        doc.rejection_reason = ''
        doc.save()
        updated += 1
    modeladmin.message_user(request, f"✅ {updated} KYC document(s) approved.", messages.SUCCESS)
admin_approve_kyc_docs.short_description = "✅ Approve selected KYC documents"
def admin_reject_kyc_docs(modeladmin, request, queryset):
    now = timezone.now()
    updated = 0
    for doc in queryset.exclude(status=KycDocStatus.REJECTED):
        doc.status = KycDocStatus.REJECTED
        doc.reviewed_by = request.user.email
        doc.reviewed_at = now
        doc.rejection_reason = "Rejected by Master Admin. Please re-upload a clearer, valid document."
        doc.save()
        updated += 1
    modeladmin.message_user(request, f"❌ {updated} KYC document(s) rejected. Store owners must re-upload.", messages.WARNING)
admin_reject_kyc_docs.short_description = "❌ Reject selected KYC documents"
class BankSettlementInline(admin.StackedInline):
    model = BankSettlementAccount
    fields = (
        'account_holder_name', 'bank_name', 'ifsc_code', 'account_type',
        'is_verified', 'weekly_payout_enabled', 'activated_by', 'activated_at', 'rejection_reason'
    )
    readonly_fields = ('submitted_at', 'submitted_by', 'activated_at', 'activated_by')
    extra = 0
    max_num = 1
    verbose_name = "Bank Settlement Account"
    verbose_name_plural = "🏦 Payout Bank Settlement Account"
    def has_add_permission(self, request, obj=None):
        return False
    def has_delete_permission(self, request, obj=None):
        return False
class KycDocumentInline(admin.TabularInline):
    model = KycDocument
    fields = ('doc_type', 'status', 'uploaded_at', 'reviewed_by', 'reviewed_at', 'rejection_reason')
    readonly_fields = ('doc_type', 'uploaded_at', 'reviewed_at')
    extra = 0
    max_num = 0
    verbose_name_plural = "📎 KYC Document Submissions"
    can_delete = False
    def has_add_permission(self, request, obj=None):
        return False
@admin.register(KycDocument)
class KycDocumentAdmin(admin.ModelAdmin):
    list_display = ('store_group', 'doc_type', 'status', 'uploaded_at', 'reviewed_by', 'reviewed_at')
    list_filter = ('status', 'doc_type')
    search_fields = ('store_group__name',)
    readonly_fields = ('uploaded_at', 'reviewed_at')
    actions = [admin_approve_kyc_docs, admin_reject_kyc_docs]
def admin_activate_bank_settlement(modeladmin, request, queryset):
    updated = queryset.filter(is_verified=False).update(
        is_verified=True,
        weekly_payout_enabled=True,
        activated_by=request.user.email,
        activated_at=timezone.now()
    )
    modeladmin.message_user(request, f"✅ {updated} bank account(s) verified & payouts activated.", messages.SUCCESS)
admin_activate_bank_settlement.short_description = "✅ Activate weekly payouts for selected accounts"
@admin.register(BankSettlementAccount)
class BankSettlementAccountAdmin(admin.ModelAdmin):
    list_display = (
        'store_group', 'account_holder_name', 'bank_name', 'ifsc_code',
        'account_type', 'is_verified', 'weekly_payout_enabled', 'submitted_at'
    )
    list_filter = ('is_verified', 'weekly_payout_enabled', 'account_type')
    search_fields = ('store_group__name', 'bank_name', 'ifsc_code', 'account_holder_name')
    readonly_fields = ('id', 'submitted_at', 'submitted_by', 'activated_at', 'activated_by')
    actions = [admin_activate_bank_settlement]
    fieldsets = (
        ('🏦 Bank Details (Submitted by Store Owner)', {
            'fields': ('store_group', 'account_holder_name', 'account_number', 'ifsc_code', 'bank_name', 'branch_name', 'account_type', 'submitted_at', 'submitted_by')
        }),
        ('🔒 Verification & Payout Activation (HQ Only)', {
            'fields': ('is_verified', 'weekly_payout_enabled', 'activated_at', 'activated_by', 'rejection_reason')
        }),
    )
class ProfessionalPortfolioInline(admin.TabularInline):
    model = ProfessionalPortfolio
    extra = 0
class ProfessionalCertificationInline(admin.TabularInline):
    model = ProfessionalCertification
    extra = 0
@admin.register(ProfessionalAccount)
class ProfessionalAccountAdmin(admin.ModelAdmin):
    list_display = ('name', 'user', 'phone_e164', 'years_experience', 'created_at')
    search_fields = ('name', 'phone_e164', 'user__email')
    inlines = [ProfessionalPortfolioInline, ProfessionalCertificationInline]
@admin.register(PayoutDestination)
class PayoutDestinationAdmin(admin.ModelAdmin):
    list_display = ('professional_account', 'type', 'verification_status', 'is_active', 'created_at')
    list_filter = ('type', 'verification_status', 'is_active')
    search_fields = ('professional_account__name', 'vpa', 'holder_name')
@admin.register(ProfessionalTip)
class ProfessionalTipAdmin(admin.ModelAdmin):
    list_display = ('professional_account', 'booking', 'amount_display', 'method', 'status', 'initiated_at')
    list_filter = ('method', 'status')
    search_fields = ('professional_account__name',)
    readonly_fields = ('id', 'initiated_at')

    @admin.display(description="Amount (₹)", ordering="amount_paise")
    def amount_display(self, obj):
        return _fmt_paise(obj.amount_paise)
class ReviewResponseInline(admin.StackedInline):
    model = ReviewResponse
    extra = 0
@admin.register(ProfessionalReview)
class ProfessionalReviewAdmin(admin.ModelAdmin):
    list_display = ('store_group', 'professional_account', 'store_rating', 'professional_rating', 'moderation_status', 'created_at')
    list_filter = ('moderation_status', 'store_rating')
    search_fields = ('store_group__name', 'professional_account__name', 'comment')
    inlines = [ReviewResponseInline]
@admin.register(ReputationAggregate)
class ReputationAggregateAdmin(admin.ModelAdmin):
    list_display = ('professional_account', 'avg_rating', 'total_reviews', 'total_services', 'updated_at')
    search_fields = ('professional_account__name',)
    readonly_fields = ('id', 'professional_account', 'avg_rating', 'total_reviews', 'total_services', 'updated_at')
    def has_add_permission(self, request):
        return False
@admin.register(ReputationConsent)
class ReputationConsentAdmin(admin.ModelAdmin):
    list_display = ('professional_account', 'portability_granted', 'updated_at')
    search_fields = ('professional_account__name',)
