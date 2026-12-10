from django.contrib import admin
from django.urls import path, include, re_path
from django.conf import settings
from django.conf.urls.static import static
from django.views.static import serve
import os
admin_path = os.environ.get('DJANGO_ADMIN_URL', 'admin/').strip('/') + '/'
urlpatterns = [
    path(admin_path, admin.site.urls),
    path('api/auth/', include('apps.authentication.urls')),
    path('api/v1/', include('apps.master_admin.urls')),
    path('api/master/', include('apps.master_admin.urls')),
    path('api/erp/', include('apps.store_erp.urls')),
    path('api/customer/', include('apps.customers.urls')),
    path('api/customers/', include('apps.customers.urls')),
    path('api/staff/', include('apps.staff.urls')),
    path('api/therapist/', include('apps.therapist_app.urls')),
]
if not getattr(settings, 'AWS_STORAGE_BUCKET_NAME', ''):
    urlpatterns += [
        re_path(r'^media/(?P<path>.*)$', serve, {'document_root': settings.MEDIA_ROOT}),
    ]
elif settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
