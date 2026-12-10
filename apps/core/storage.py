import os
import uuid
from django.core.files.storage import default_storage
from django.utils.text import slugify

MAX_STORE_PHOTOS = 5


def save_store_photo_file(uploaded_file, store_name_or_id="store"):
    """Save an uploaded image to the configured default storage (AWS S3 or local media) and return its URL."""
    ext = os.path.splitext(getattr(uploaded_file, "name", "") or "")[1].lower()
    if ext not in (".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif"):
        ext = ".jpg"
    folder = slugify(str(store_name_or_id)) or "store"
    filename = f"stores/{folder}/{uuid.uuid4().hex[:12]}{ext}"
    saved_path = default_storage.save(filename, uploaded_file)
    return default_storage.url(saved_path)


def sync_store_public_photos(store, photo_urls):
    """Persist up to 5 photo URLs to StorePublicProfile (cover_image_url = first, gallery = list)."""
    from apps.core.models import StorePublicProfile

    clean_urls = []
    seen = set()
    for url in photo_urls or []:
        u = (str(url or "")).strip()
        if u and u not in seen:
            seen.add(u)
            clean_urls.append(u)
        if len(clean_urls) >= MAX_STORE_PHOTOS:
            break

    profile, _ = StorePublicProfile.objects.get_or_create(
        store=store,
        defaults={"slug": slugify(store.name) or f"store-{store.id}"},
    )
    profile.cover_image_url = clean_urls[0] if clean_urls else None
    profile.gallery = clean_urls
    profile.save(update_fields=["cover_image_url", "gallery"])
    return profile


def get_store_photo_slots(store):
    """Return a 5-element list of photo URLs for a Store (reading StorePublicProfile)."""
    slots = ["", "", "", "", ""]
    if not store:
        return slots
    profile = getattr(store, "public_profile", None)
    if not profile:
        return slots
    urls = []
    if profile.cover_image_url:
        urls.append(profile.cover_image_url)
    for item in (profile.gallery or []):
        if item and item not in urls:
            urls.append(item)
    for idx, u in enumerate(urls[:MAX_STORE_PHOTOS]):
        slots[idx] = u
    return slots


def build_absolute_media_url(url, request=None):
    """Convert relative /media/... URLs into absolute URLs when a request is available; leave S3/https URLs untouched."""
    if not url:
        return None
    s = str(url).strip()
    if not s:
        return None
    if s.startswith("http://") or s.startswith("https://") or s.startswith("data:"):
        return s
    if request is not None:
        return request.build_absolute_uri(s)
    return s
