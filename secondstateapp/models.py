from django.contrib.auth.models import User
from django.db import models, transaction
from django.db.models import Max, Q
from PIL import Image
from io import BytesIO
from django.core.files.base import ContentFile
import os


class SoldPiece(models.Model):
    # Keep it simple + match the spreadsheet
    date = models.DateField(blank=True, null=True)
    artist = models.CharField(max_length=255, blank=True, null=True)
    title = models.CharField(max_length=255, blank=True, null=True)  # from "Name"
    sale_location = models.CharField(max_length=255, blank=True, null=True)
    sold_hammer_price = models.DecimalField(max_digits=12, decimal_places=2, blank=True, null=True)
    link_to_sale = models.URLField(max_length=1000, blank=True, null=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-id"]

    def __str__(self):
        return f"{self.artist} — {self.title}"


class Artwork(models.Model):
    title = models.CharField(max_length=255)
    artist = models.CharField(max_length=255)
    year = models.CharField(max_length=10, blank=True, null=True)
    medium = models.CharField(max_length=255, blank=True, null=True)
    paper_type = models.CharField(max_length=255, blank=True, null=True)
    printer = models.CharField(max_length=255, blank=True, null=True)
    publisher = models.CharField(max_length=255, blank=True, null=True)
    edition_size = models.CharField(max_length=50, blank=True, null=True)
    dimensions_text = models.CharField(max_length=255, blank=True, null=True)
    sheet_size = models.CharField(max_length=255, blank=True, null=True)
    catalog_number = models.CharField(max_length=255, blank=True, null=True)
    description = models.TextField(blank=True)
    catalog_description = models.TextField(
        blank=True,
        default="",
        help_text="Public-facing description displayed under Literature on the artwork page.",
    )
    price = models.DecimalField(max_digits=10, decimal_places=2)
    is_available = models.BooleanField(default=True)
    display_order = models.PositiveIntegerField(default=0, db_index=True)

    class Meta:
        ordering = ["display_order", "id"]

    def __init__(self, *args, **kwargs):
        self._display_order_was_set = "display_order" in kwargs
        super().__init__(*args, **kwargs)

    @classmethod
    def next_display_order(cls):
        max_order = cls.objects.aggregate(max_order=Max("display_order"))["max_order"]
        return 0 if max_order is None else max_order + 1

    def save(self, *args, **kwargs):
        if (
            self._state.adding
            and not self._display_order_was_set
            and self.display_order == 0
            and type(self).objects.exists()
        ):
            self.display_order = type(self).next_display_order()
        super().save(*args, **kwargs)

    @property
    def formatted_price(self):
        if self.price is None:
            return ""
        return f"$ {int(self.price):,}"

    def __str__(self):
        return f"{self.artist} - {self.title}"


class ArtworkImage(models.Model):
    artwork = models.ForeignKey("Artwork", related_name="images", on_delete=models.CASCADE)
    image = models.ImageField(upload_to="artworks/")
    display_order = models.PositiveIntegerField(default=0, db_index=True)

    class Meta:
        ordering = ["display_order", "id"]

    def __init__(self, *args, **kwargs):
        self._display_order_was_set = "display_order" in kwargs
        super().__init__(*args, **kwargs)

    def save(self, *args, **kwargs):
        if self._state.adding and not self._display_order_was_set and self.display_order == 0:
            # Share the parent lock with photo reordering, so an upload always
            # appends to the latest saved order without changing existing photos.
            with transaction.atomic():
                Artwork.objects.select_for_update().only("pk").get(pk=self.artwork_id)
                max_order = type(self).objects.filter(artwork_id=self.artwork_id).aggregate(
                    max_order=Max("display_order")
                )["max_order"]
                self.display_order = 0 if max_order is None else max_order + 1
                super().save(*args, **kwargs)
        else:
            super().save(*args, **kwargs)
        # Save the original first so self.image.path exists.
        if not self.image:
            return
        img = Image.open(self.image.path)
        # Fix orientation from phones (optional but useful)
        try:
            from PIL import ImageOps
            img = ImageOps.exif_transpose(img)
        except Exception:
            pass
        # Convert to RGB for JPEG
        if img.mode in ("RGBA", "P"):
            img = img.convert("RGB")
        # Resize: cap the long edge (pick your number)
        MAX_EDGE = 2000
        img.thumbnail((MAX_EDGE, MAX_EDGE), Image.Resampling.LANCZOS)
        # Re-encode as JPEG with quality
        buffer = BytesIO()
        img.save(buffer, format="JPEG", quality=82, optimize=True, progressive=True)
        base, _ext = os.path.splitext(os.path.basename(self.image.name))
        new_name = f"artworks/{base}.jpg"
        self.image.save(new_name, ContentFile(buffer.getvalue()), save=False)
        super().save(update_fields=["image"])


class UserProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="profile")
    display_name = models.CharField(max_length=120, blank=True)
    bio = models.TextField(blank=True)
    favorite_artists = models.TextField(blank=True)
    avatar = models.ImageField(upload_to="profiles/", blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["user__username"]

    def __str__(self):
        return self.display_name or self.user.username

    @property
    def public_name(self):
        return self.display_name or self.user.username

    @property
    def favorite_artists_list(self):
        raw_value = (self.favorite_artists or "").replace("\n", ",")
        return [item.strip() for item in raw_value.split(",") if item.strip()]


class SharedArtistWatchlist(models.Model):
    """Portable public watch configuration, separate from machine-local settings."""

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    entries = models.JSONField(default=list)
    artist_artprice_links = models.JSONField(default=dict)
    coverage = models.JSONField(default=list)
    updated_at = models.DateTimeField(auto_now=True)


class AuctionWatchArtist(models.Model):
    """A persistent artist identity imported through the Artist Watchlist."""

    name = models.CharField(max_length=255)
    normalized_name = models.CharField(max_length=255, unique=True)
    artprice_url = models.URLField(max_length=2000, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name", "id"]

    def __str__(self):
        return self.name


class AuctionWatchLot(models.Model):
    """A normalized auction lot synced from the desktop Artist Watchlist."""

    source = models.CharField(max_length=80)
    source_lot_id = models.CharField(max_length=255)
    # Retain withdrawn catalog entries and their history without displaying
    # them alongside the explicitly verified replacement listing.
    superseded_by = models.ForeignKey(
        "self", blank=True, null=True, on_delete=models.PROTECT,
        related_name="superseded_lots",
    )
    artist = models.CharField(max_length=255, blank=True)
    artist_watchlist_name = models.CharField(max_length=255, blank=True)
    watchlist_artist = models.ForeignKey(
        AuctionWatchArtist,
        related_name="lots",
        blank=True,
        null=True,
        on_delete=models.SET_NULL,
    )
    title = models.CharField(max_length=500, blank=True)
    medium = models.CharField(max_length=500, blank=True)
    auction_house = models.CharField(max_length=255, blank=True)
    sale_title = models.CharField(max_length=500, blank=True)
    lot_number = models.CharField(max_length=80, blank=True)
    location = models.CharField(max_length=255, blank=True)
    random_lot = models.BooleanField(default=False, db_default=False)
    event_at = models.DateTimeField(blank=True, null=True, db_index=True)
    is_all_day = models.BooleanField(default=False)
    estimate_low = models.DecimalField(max_digits=15, decimal_places=2, blank=True, null=True)
    estimate_high = models.DecimalField(max_digits=15, decimal_places=2, blank=True, null=True)
    currency = models.CharField(max_length=8, blank=True)
    current_bid = models.DecimalField(max_digits=15, decimal_places=2, blank=True, null=True)
    bid_count = models.PositiveIntegerField(blank=True, null=True)
    sold_price = models.DecimalField(max_digits=15, decimal_places=2, blank=True, null=True)
    sold_currency = models.CharField(max_length=8, blank=True)
    won_by_us = models.BooleanField(
        default=False, verbose_name="Won by SECONDSTATE",
        help_text="Confirmed purchase by SECONDSTATE; preserved across auction refreshes.",
    )
    lot_url = models.URLField(max_length=2000, blank=True)
    sale_url = models.URLField(max_length=2000, blank=True)
    image_url = models.URLField(max_length=2000, blank=True)
    artprice_url = models.URLField(max_length=2000, blank=True)
    source_status = models.CharField(max_length=24, blank=True, default="unchanged")
    active = models.BooleanField(default=True, db_index=True)
    source_first_seen_at = models.DateTimeField(blank=True, null=True)
    source_last_seen_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    synced_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["event_at", "auction_house", "artist", "id"]
        indexes = [models.Index(fields=["event_at"], condition=models.Q(random_lot=True), name="random_lot_sale_date")]
        constraints = [
            models.UniqueConstraint(
                fields=("source", "source_lot_id"),
                name="unique_auction_watch_source_lot",
            )
        ]

    def __str__(self):
        label = self.artist_watchlist_name or self.artist or "Unknown artist"
        return f"{label} - {self.title or self.source_lot_id}"


class AuctionLotSupersessionReceipt(models.Model):
    """Persist the exact display-state changes made by a reviewed cleanup."""

    operation = models.CharField(max_length=80)
    lot = models.ForeignKey(AuctionWatchLot, on_delete=models.PROTECT, related_name="supersession_receipts")
    replacement = models.ForeignKey(AuctionWatchLot, on_delete=models.PROTECT, related_name="+")
    active_before = models.BooleanField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=("operation", "lot"), name="unique_calendar_supersession_receipt")]


class AuctionLotReconciliation(models.Model):
    """Idempotent reviewed API operation and its durable reversible receipt."""

    operation = models.CharField(max_length=76, unique=True)
    request_hash = models.CharField(max_length=64)
    receipt = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)


class AuctionLotMarketReview(models.Model):
    """Evidence and disposition for one version of a Calendar lot's catalog facts."""

    class Status(models.TextChoices):
        MISMATCH = "mismatch", "Market mismatch"
        CLEAR = "clear", "No mismatch found"
        UNCERTAIN = "uncertain", "Insufficient evidence"

    lot = models.OneToOneField(AuctionWatchLot, on_delete=models.CASCADE, related_name="market_review")
    fingerprint = models.CharField(max_length=64)
    revision = models.PositiveIntegerField(default=1)
    status = models.CharField(max_length=12, choices=Status.choices)
    reason = models.TextField()
    sale_market = models.CharField(max_length=200, blank=True)
    stronger_market = models.CharField(max_length=200, blank=True)
    sources = models.JSONField(default=list)
    reviewed_at = models.DateTimeField(auto_now=True)


class CalendarTrackedArtist(models.Model):
    """Staff additions to the file roster and the general Invaluable search."""

    name = models.CharField(max_length=160)
    identity = models.CharField(max_length=320, unique=True)
    added_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    added_at = models.DateTimeField(auto_now_add=True)


class AuctionLotDiscoveryReview(models.Model):
    """The worker's most recent decision, tied to the evidence for this lot."""

    lot = models.OneToOneField(AuctionWatchLot, on_delete=models.CASCADE, related_name="discovery_review")
    fingerprint = models.CharField(max_length=64)
    revision = models.PositiveIntegerField(default=1)
    labels = models.JSONField(default=list, blank=True)
    reason = models.TextField()
    cautions = models.TextField(blank=True)
    sources = models.JSONField(default=list, blank=True)
    reviewed_at = models.DateTimeField(auto_now=True)


class AuctionLotDiscoveryFeedback(models.Model):
    """Staff preference stays attached to the saved lot across worker reviews."""

    class Choice(models.TextChoices):
        INTERESTING = "interesting", "Interesting"
        PASS = "pass", "Pass"
        TRACK = "track", "Track"

    lot = models.OneToOneField(AuctionWatchLot, on_delete=models.CASCADE, related_name="discovery_feedback")
    feedback = models.CharField(max_length=16, choices=Choice.choices, blank=True)
    updated_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)


class AuctionMaxBidAnalysis(models.Model):
    """Normalized Artprice comparables and maximum-bid calculations for one lot."""

    class ResaleMethod(models.TextChoices):
        MEDIAN = "median", "Median"
        MEAN = "mean", "Mean"
        RECENT = "recent", "Recent records"
        MAX = "max", "Maximum"
        MIN = "min", "Minimum"
        MANUAL = "manual", "Manual"

    lot = models.OneToOneField(
        AuctionWatchLot,
        on_delete=models.CASCADE,
        related_name="max_bid_analysis",
    )
    source_filename = models.CharField(max_length=255)
    sources = models.JSONField(default=list, blank=True)
    currency = models.CharField(max_length=8, default="USD")
    resale_method = models.CharField(max_length=12, choices=ResaleMethod.choices)
    manual_resale_value = models.DecimalField(max_digits=15, decimal_places=2, blank=True, null=True)
    recent_count = models.PositiveIntegerField(default=3)
    expected_resale_hammer = models.DecimalField(max_digits=15, decimal_places=2)
    net_resale_proceeds = models.DecimalField(max_digits=15, decimal_places=2)
    inbound_shipping = models.DecimalField(max_digits=15, decimal_places=2)
    target_profit = models.DecimalField(max_digits=15, decimal_places=2)
    seller_commission_pct = models.DecimalField(max_digits=7, decimal_places=2)
    outbound_shipping = models.DecimalField(max_digits=15, decimal_places=2)
    other_resale_costs = models.DecimalField(max_digits=15, decimal_places=2)
    premium_min = models.PositiveSmallIntegerField()
    premium_max = models.PositiveSmallIntegerField()
    sold_records_count = models.PositiveIntegerField()
    comparables = models.JSONField(default=list, blank=True)
    bid_rows = models.JSONField(default=list, blank=True)
    created_by = models.ForeignKey(
        User,
        blank=True,
        null=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at", "-id"]
        verbose_name = "auction max-bid analysis"
        verbose_name_plural = "auction max-bid analyses"

    def __str__(self):
        return f"{self.lot} ({self.get_resale_method_display()})"


class LiveArtResaleAnalysis(models.Model):
    """Private resale bids from LiveArt research and saved Artprice comps."""

    lot = models.OneToOneField(
        AuctionWatchLot,
        on_delete=models.CASCADE,
        related_name="liveart_resale_analysis",
    )
    subject_match = models.JSONField(default=dict, blank=True)
    subject_matches = models.JSONField(default=list, blank=True)
    candidates = models.JSONField(default=list, blank=True)
    selected_ids = models.JSONField(default=list, blank=True)
    assumptions = models.JSONField(default=dict, blank=True)
    scenarios = models.JSONField(default=list, blank=True)
    source_summary = models.JSONField(default=dict, blank=True)
    search_context = models.JSONField(default=dict, blank=True)
    retrieved_at = models.DateTimeField()
    data_units_spent = models.DecimalField(max_digits=8, decimal_places=1, null=True, blank=True)
    created_by = models.ForeignKey(
        User,
        blank=True,
        null=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at", "-id"]
        verbose_name = "LiveArt resale analysis"
        verbose_name_plural = "LiveArt resale analyses"

    def __str__(self):
        return f"{self.lot} (LiveArt resale)"


class AuctionBidBoardAnalysis(models.Model):
    """Saved Archive costs, evidence provenance, and conditional bid ceilings."""

    lot = models.OneToOneField(AuctionWatchLot, on_delete=models.CASCADE, related_name="bid_board_analysis")
    assumptions = models.JSONField(default=dict, blank=True)
    selected_ids = models.JSONField(default=list, blank=True)
    evidence_snapshot = models.JSONField(default=dict, blank=True)
    analysis = models.JSONField(default=dict, blank=True)
    include_in_email = models.BooleanField(default=False)
    updated_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at", "-id"]


class LotResaleResearch(models.Model):
    """Staff placement research, independent of the saved acquisition decision."""

    lot = models.OneToOneField(AuctionWatchLot, on_delete=models.CASCADE, related_name="resale_research")
    status = models.CharField(max_length=12, choices=[("ready", "Ready"), ("limited", "Limited evidence")])
    summary = models.TextField()
    resale_unit = models.CharField(max_length=200)
    venues = models.JSONField(default=list)
    version = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")


class HouseProposalEntry(models.Model):
    """One resale unit in one recipient's seasonal selection."""

    lot = models.ForeignKey(AuctionWatchLot, on_delete=models.CASCADE, related_name="proposal_entries")
    work_key = models.CharField(max_length=80, default="lot")
    house = models.CharField(max_length=255)
    house_key = models.SlugField(max_length=255, allow_unicode=True)
    season = models.CharField(max_length=8, choices=[("spring", "Spring"), ("fall", "Fall")])
    year = models.PositiveSmallIntegerField()
    sort_order = models.PositiveIntegerField(default=0)
    artist = models.CharField(max_length=255)
    title = models.CharField(max_length=500)
    year_text = models.CharField(max_length=80, blank=True)
    medium = models.CharField(max_length=500, blank=True)
    dimensions = models.CharField(max_length=500, blank=True)
    edition = models.CharField(max_length=500, blank=True)
    object_notes = models.TextField(blank=True)
    description = models.TextField()
    provenance = models.TextField(blank=True)
    literature = models.TextField(blank=True)
    condition = models.TextField(blank=True)
    image_url = models.CharField(max_length=2000, blank=True)
    estimate_currency = models.CharField(max_length=3, default="USD")
    estimate_low = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True)
    estimate_high = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True)

    class Meta:
        ordering = ["sort_order", "artist", "title", "pk"]
        constraints = [models.UniqueConstraint(
            fields=["lot", "work_key", "house_key", "season", "year"], name="unique_house_season_work",
        )]
        indexes = [models.Index(fields=["season", "year", "house_key"], name="proposal_season_house")]


class AuctionReminderDelivery(models.Model):
    """Idempotency and delivery audit record for one daily reminder digest."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"

    target_date = models.DateField(db_index=True)
    days_before = models.PositiveSmallIntegerField()
    recipient_hash = models.CharField(max_length=64)
    recipient_display = models.CharField(max_length=32, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    twilio_message_sid = models.CharField(max_length=64, blank=True)
    twilio_status = models.CharField(max_length=32, blank=True)
    covered_sale_hashes = models.JSONField(default=list, blank=True)
    error = models.TextField(blank=True)
    attempted_at = models.DateTimeField(blank=True, null=True)
    sent_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-target_date", "days_before", "recipient_display"]
        constraints = [
            models.UniqueConstraint(
                fields=("target_date", "days_before", "recipient_hash"),
                name="unique_auction_reminder_digest",
            )
        ]

    def __str__(self):
        return f"{self.target_date} ({self.days_before}d) to {self.recipient_display or 'recipient'}"


class AuctionReminderControl(models.Model):
    """Singleton operational switch and audit summary for auction reminder delivery."""

    singleton_key = models.PositiveSmallIntegerField(default=1, unique=True, editable=False)
    active = models.BooleanField(default=False)
    started_at = models.DateTimeField(blank=True, null=True)
    paused_at = models.DateTimeField(blank=True, null=True)
    updated_by = models.ForeignKey(
        User,
        blank=True,
        null=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    last_run_at = models.DateTimeField(blank=True, null=True)
    last_run_source = models.CharField(max_length=24, blank=True)
    last_run_status = models.CharField(max_length=24, blank=True)
    last_run_summary = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "auction reminder control"
        verbose_name_plural = "auction reminder control"

    @classmethod
    def load(cls) -> "AuctionReminderControl":
        control, _created = cls.objects.get_or_create(singleton_key=1)
        return control

    def __str__(self):
        return "Auction reminder texts: active" if self.active else "Auction reminder texts: paused"


class AuctionEmailBatch(models.Model):
    """One shared manual auction-lot email tray and its delivery history."""

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SENDING = "sending", "Sending"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"

    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT, db_index=True)
    is_active = models.BooleanField(default=True, db_index=True)
    requested_by = models.ForeignKey(
        User,
        blank=True,
        null=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    recipient_keys = models.JSONField(default=list, blank=True)
    recipient_snapshot = models.JSONField(default=list, blank=True)
    subject_snapshot = models.TextField(blank=True)
    html_body_snapshot = models.TextField(blank=True)
    text_body_snapshot = models.TextField(blank=True)
    gmail_message_id = models.CharField(max_length=255, blank=True)
    attempt_count = models.PositiveIntegerField(default=0)
    attempted_at = models.DateTimeField(blank=True, null=True)
    sent_at = models.DateTimeField(blank=True, null=True)
    failure_summary = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=("is_active",),
                condition=Q(is_active=True),
                name="unique_active_auction_email_batch",
            ),
            models.CheckConstraint(
                condition=(
                    Q(is_active=True, status__in=("draft", "sending", "failed"))
                    | Q(is_active=False, status="sent")
                ),
                name="auction_email_batch_active_status",
            ),
        ]

    def __str__(self):
        return f"Auction email batch {self.pk or 'new'} ({self.status})"


class AuctionEmailBatchItem(models.Model):
    """A selected lot plus the staff attribution and send-time lot snapshot."""

    batch = models.ForeignKey(AuctionEmailBatch, related_name="items", on_delete=models.CASCADE)
    lot = models.ForeignKey(AuctionWatchLot, related_name="email_batch_items", on_delete=models.PROTECT)
    selected_by = models.ForeignKey(
        User,
        blank=True,
        null=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    selected_at = models.DateTimeField(auto_now_add=True)
    lot_snapshot = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["selected_at", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=("batch", "lot"),
                name="unique_auction_email_batch_lot",
            )
        ]

    def __str__(self):
        return f"{self.lot} in batch {self.batch_id}"


# Register the Calendar research queue models.
from .research_queue_models import ResearchQueueItem, ResearchQueueOperation, ResearchQueueRun, ResearchQueueRunItem, ResearchQueueState  # noqa: E402,F401
