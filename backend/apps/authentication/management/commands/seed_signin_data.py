"""Seed deterministic demo sign-in users for Ulimi Connect."""

from __future__ import annotations

from dataclasses import dataclass

from django.core.management.base import BaseCommand

from apps.authentication.models import User


@dataclass(frozen=True)
class DemoAccount:
    email: str
    phone: str
    full_name: str
    role: str
    is_staff: bool = False
    nrc: str = ""


class Command(BaseCommand):
    help = "Seed deterministic demo users for frontend sign-in"

    DEFAULT_PASSWORD = "UlimiConnect@2026!"

    DEMO_ACCOUNTS = [
        DemoAccount("admin.demo@ulimiconnect.local", "+260977000100", "System Admin Demo", "system_admin", True),
        DemoAccount("moderator.demo@ulimiconnect.local", "+260977000110", "Moderator Demo", "moderator"),
        DemoAccount("officer.demo@ulimiconnect.local", "+260977000120", "Extension Officer Demo", "camp_extension_officer"),
        DemoAccount("buyer.demo@ulimiconnect.local", "+260977000130", "Buyer Demo", "buyer"),
        DemoAccount("farmer.demo@ulimiconnect.local", "+260977000202", "Farmer Demo", "farmer", False, nrc="111111/11/1"),
        DemoAccount("leader.demo@ulimiconnect.local", "+260977000205", "Cooperative Leader Demo", "farmer_cooperative_leader", False, nrc="333333/33/3"),
    ]

    def add_arguments(self, parser):
        parser.add_argument(
            "--password",
            default=self.DEFAULT_PASSWORD,
            help="Password assigned to all demo accounts.",
        )

    def handle(self, *args, **options):
        password = str(options["password"] or self.DEFAULT_PASSWORD)
        admin_account = next(account for account in self.DEMO_ACCOUNTS if account.role == "system_admin")
        admin = self._upsert_user(admin_account, password=password)

        for account in self.DEMO_ACCOUNTS:
            if account.role == "system_admin":
                continue
            self._upsert_user(account, password=password, created_by=admin)

        self.stdout.write(self.style.SUCCESS("Demo sign-in accounts seeded."))
        self.stdout.write(f"Password for all demo accounts: {password}")
        self.stdout.write("Accounts:")
        for account in self.DEMO_ACCOUNTS:
            nrc_info = f" | NRC: {account.nrc}" if account.nrc else ""
            self.stdout.write(f"- {account.email} | {account.phone} | {account.role}{nrc_info}")

    def _upsert_user(
        self,
        account: DemoAccount,
        *,
        password: str,
        created_by: User | None = None,
    ) -> User:
        user = User.objects.filter(email=account.email).first()
        if user is None:
            user = User.objects.filter(phone_number=account.phone).first()
        if user is None:
            user = User(
                email=account.email,
                phone_number=account.phone,
                full_name=account.full_name,
                role=account.role,
            )

        user.full_name = account.full_name
        if user.pk and user.role != account.role:
            user._skip_role_guard = True
        user.role = account.role
        user.is_staff = account.is_staff
        user.is_superuser = account.is_staff
        user.is_active = True
        user.must_change_password = False
        if user.email != account.email and not User.objects.exclude(pk=user.pk).filter(email=account.email).exists():
            user.email = account.email
        if user.phone_number != account.phone and not User.objects.exclude(pk=user.pk).filter(phone_number=account.phone).exists():
            user.phone_number = account.phone
        if created_by is not None and user.created_by_id is None:
            user.created_by = created_by
        user.set_password(password)
        user.save()
        return user
