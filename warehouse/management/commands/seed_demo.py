"""
Management command to seed deterministic demo data for VECTRA.

Seeds:
1. All 25 warehouse grid locations (A1 transfer point, B1-E5 storage).
2. Centralized RBAC role groups (Admin, Auditor, Technician).
3. Evaluator accounts configured via EVAL_* environment variables.
4. Single warehouse shuttle unit (SH-001) in IDLE state with 87% battery.
5. Synthetic inventory (12 active pallets, 12 free locations) and 7-day movement history.

Deterministic, transactional, and idempotent.
"""

import datetime
import os
from zoneinfo import ZoneInfo
from django.contrib.auth.models import Group, User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import UserAuthState
from accounts.roles import (
    ROLE_ADMIN,
    ROLE_AUDITOR,
    ROLE_TECHNICIAN,
    ensure_role_groups,
)
from shuttle.models import Shuttle
from warehouse.models import Pallet, StockMovement, StorageLocation


class Command(BaseCommand):
    help = "Seed deterministic demo dataset, evaluator users, grid locations, shuttle, and 7-day movement history."

    def handle(self, *args, **options):
        # 1. Validate required environment variables before any mutation
        env_vars = {
            "admin_user": os.environ.get("EVAL_ADMIN_USERNAME", "").strip(),
            "admin_pass": os.environ.get("EVAL_ADMIN_PASSWORD", "").strip(),
            "auditor_user": os.environ.get("EVAL_AUDITOR_USERNAME", "").strip(),
            "auditor_pass": os.environ.get("EVAL_AUDITOR_PASSWORD", "").strip(),
            "tech_user": os.environ.get("EVAL_TECHNICIAN_USERNAME", "").strip(),
            "tech_pass": os.environ.get("EVAL_TECHNICIAN_PASSWORD", "").strip(),
        }

        missing_vars = [k for k, v in env_vars.items() if not v]
        if missing_vars:
            raise CommandError(
                "Missing required evaluator environment variables. "
                "The following must be set: EVAL_ADMIN_USERNAME, EVAL_ADMIN_PASSWORD, "
                "EVAL_AUDITOR_USERNAME, EVAL_AUDITOR_PASSWORD, EVAL_TECHNICIAN_USERNAME, EVAL_TECHNICIAN_PASSWORD."
            )

        # Ensure usernames across the three roles are distinct
        usernames = [env_vars["admin_user"], env_vars["auditor_user"], env_vars["tech_user"]]
        if len(set(usernames)) < 3:
            raise CommandError("Evaluator usernames across Admin, Auditor, and Technician must be distinct.")

        with transaction.atomic():
            self._seed_grid_locations()
            user_map = self._seed_users(env_vars)
            self._seed_shuttle()
            self._seed_inventory(user_map[ROLE_TECHNICIAN])

        self.stdout.write(self.style.SUCCESS("VECTRA demo seeding completed successfully."))

    def _seed_grid_locations(self):
        """Initialize or verify the 25 warehouse grid locations."""
        for row in range(1, 6):
            for col in ["A", "B", "C", "D", "E"]:
                code = f"{col}{row}"
                expected_transfer = (code == "A1")

                existing = StorageLocation.objects.filter(code=code).first()
                if existing:
                    if (
                        existing.row != row
                        or existing.column != col
                        or existing.is_transfer_point != expected_transfer
                    ):
                        raise CommandError(
                            f"Inconsistent grid location detected for {code}: "
                            f"row={existing.row}, col={existing.column}, is_transfer_point={existing.is_transfer_point}."
                        )
                else:
                    StorageLocation.objects.create(
                        code=code,
                        row=row,
                        column=col,
                        is_transfer_point=expected_transfer,
                    )
        self.stdout.write("Grid locations (25 slots) verified.")

    def _seed_users(self, env_vars: dict) -> dict:
        """Create or update evaluator users for the 3 roles."""
        groups = ensure_role_groups()
        role_configs = [
            (ROLE_ADMIN, env_vars["admin_user"], env_vars["admin_pass"]),
            (ROLE_AUDITOR, env_vars["auditor_user"], env_vars["auditor_pass"]),
            (ROLE_TECHNICIAN, env_vars["tech_user"], env_vars["tech_pass"]),
        ]

        user_map = {}
        all_role_groups = list(groups.values())

        for role_name, username, password in role_configs:
            user = User.objects.filter(username=username).first()
            if user:
                # Existing user: update password if changed and increment token version
                if not user.check_password(password):
                    user.set_password(password)
                    auth_state, _ = UserAuthState.objects.get_or_create(user=user)
                    auth_state.increment_version()
                else:
                    UserAuthState.objects.get_or_create(user=user)

                user.is_active = True
                user.is_staff = False
                user.is_superuser = False
                user.save()

                # Ensure user has only the designated role group
                user.groups.remove(*[g for g in all_role_groups if g.name != role_name])
                user.groups.add(groups[role_name])
            else:
                user = User.objects.create_user(
                    username=username,
                    password=password,
                    is_active=True,
                    is_staff=False,
                    is_superuser=False,
                )
                user.groups.add(groups[role_name])
                UserAuthState.objects.create(user=user, token_version=1)

            user_map[role_name] = user

        self.stdout.write("Evaluator demo users verified.")
        return user_map

    def _seed_shuttle(self):
        """Create or verify designated warehouse shuttle SH-001."""
        shuttle = Shuttle.objects.filter(identifier="SH-001").first()
        if not shuttle:
            Shuttle.objects.create(
                identifier="SH-001",
                status=Shuttle.Status.IDLE,
                battery_percentage=87,
            )
            self.stdout.write("Shuttle SH-001 initialized (IDLE, 87%).")
        else:
            self.stdout.write("Shuttle SH-001 verified (existing status preserved).")

    def _seed_inventory(self, operator: User):
        """Seed 12 active pallets, 12 free locations, and 7-day movement history."""
        # Check seed marker
        if Pallet.objects.filter(pallet_number__startswith="PLT-DEMO-").exists():
            self.stdout.write("Demo inventory already seeded; skipping inventory generation.")
            return

        tz = ZoneInfo("Asia/Kolkata")
        now = timezone.now().astimezone(tz)
        today = now.date()

        # Day offsets
        d0 = today - datetime.timedelta(days=6)
        d1 = today - datetime.timedelta(days=5)
        d2 = today - datetime.timedelta(days=4)
        d3 = today - datetime.timedelta(days=3)
        d4 = today - datetime.timedelta(days=2)
        d5 = today - datetime.timedelta(days=1)
        d6 = today

        transfer_a1 = StorageLocation.objects.get(code="A1")

        # Active pallets specification (12 items)
        active_items = [
            ("PLT-DEMO-001", "BC-DEMO-001", "B1", "Precision Bearings", 150, d0, 9, 30),
            ("PLT-DEMO-002", "BC-DEMO-002", "B2", "Hydraulic Cylinders", 40, d0, 10, 15),
            ("PLT-DEMO-003", "BC-DEMO-003", "B3", "Industrial Valves", 85, d0, 11, 0),
            ("PLT-DEMO-004", "BC-DEMO-004", "B4", "Lithium Battery Cells", 500, d0, 14, 20),
            ("PLT-DEMO-005", "BC-DEMO-005", "B5", "Servo Motors", 60, d0, 15, 45),
            ("PLT-DEMO-006", "BC-DEMO-006", "C1", "Planetary Gearboxes", 30, d0, 16, 30),
            ("PLT-DEMO-007", "BC-DEMO-007", "C2", "Pneumatic Actuators", 120, d1, 10, 0),
            ("PLT-DEMO-008", "BC-DEMO-008", "C3", "Optical Sensors", 250, d1, 14, 0),
            ("PLT-DEMO-009", "BC-DEMO-009", "C4", "Variable Frequency Drives", 45, d2, 9, 15),
            ("PLT-DEMO-010", "BC-DEMO-010", "C5", "Steel Fasteners", 1000, d2, 11, 30),
            ("PLT-DEMO-011", "BC-DEMO-011", "D1", "Copper Tubing", 80, d4, 10, 45),
            ("PLT-DEMO-012", "BC-DEMO-012", "D2", "Control Panels", 25, d6, 9, 0),
        ]

        for p_num, b_code, loc_code, prod_name, qty, day, hr, mn in active_items:
            loc = StorageLocation.objects.get(code=loc_code)
            load_dt = datetime.datetime.combine(day, datetime.time(hr, mn), tzinfo=tz)

            pallet = Pallet.objects.create(
                pallet_number=p_num,
                barcode=b_code,
                product_name=prod_name,
                quantity=qty,
                location=loc,
                loaded_at=load_dt,
                unloaded_at=None,
            )
            StockMovement.objects.create(
                pallet=pallet,
                location=loc,
                performed_by=operator,
                operation_type=StockMovement.OperationType.LOAD,
                timestamp=load_dt,
            )

        # Historical unloaded pallets for 7-day variation (slots freed before today)
        # H1: D3 loaded on d2, unloaded on d3
        h1_loc = StorageLocation.objects.get(code="D3")
        h1_load_dt = datetime.datetime.combine(d2, datetime.time(14, 0), tzinfo=tz)
        h1_unload_dt = datetime.datetime.combine(d3, datetime.time(15, 30), tzinfo=tz)

        p_h1 = Pallet.objects.create(
            pallet_number="PLT-DEMO-013",
            barcode="BC-DEMO-013",
            product_name="Aluminum Extrusions",
            quantity=75,
            location=None,
            loaded_at=h1_load_dt,
            unloaded_at=h1_unload_dt,
        )
        StockMovement.objects.create(
            pallet=p_h1,
            location=h1_loc,
            performed_by=operator,
            operation_type=StockMovement.OperationType.LOAD,
            timestamp=h1_load_dt,
        )
        StockMovement.objects.create(
            pallet=p_h1,
            location=h1_loc,
            performed_by=operator,
            operation_type=StockMovement.OperationType.UNLOAD,
            timestamp=h1_unload_dt,
        )

        # H2: D4 loaded on d4, unloaded on d5
        h2_loc = StorageLocation.objects.get(code="D4")
        h2_load_dt = datetime.datetime.combine(d4, datetime.time(14, 30), tzinfo=tz)
        h2_unload_dt = datetime.datetime.combine(d5, datetime.time(16, 0), tzinfo=tz)

        p_h2 = Pallet.objects.create(
            pallet_number="PLT-DEMO-014",
            barcode="BC-DEMO-014",
            product_name="Thermal Insulators",
            quantity=110,
            location=None,
            loaded_at=h2_load_dt,
            unloaded_at=h2_unload_dt,
        )
        StockMovement.objects.create(
            pallet=p_h2,
            location=h2_loc,
            performed_by=operator,
            operation_type=StockMovement.OperationType.LOAD,
            timestamp=h2_load_dt,
        )
        StockMovement.objects.create(
            pallet=p_h2,
            location=h2_loc,
            performed_by=operator,
            operation_type=StockMovement.OperationType.UNLOAD,
            timestamp=h2_unload_dt,
        )

        self.stdout.write("Synthetic inventory seeded: 12 active pallets, 12 free storage slots, 7-day movement variation.")
