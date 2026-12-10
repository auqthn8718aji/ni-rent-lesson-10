"""Manager class for handling apartment management operations."""

from datetime import datetime

from src.models import (
    Apartment,
    ApartmentEvent,
    ApartmentSettlement,
    Bill,
    Parameters,
    Tenant,
    TenantBlacklistEntry,
    TenantSettlement,
    Transfer,
)


class Manager:
    """Load data and manage apartments, tenants, transfers, bills and events.

    Example:
        manager = Manager(Parameters())
        manager.get_apartment("apart-polanka")

    """

    def __init__(self, parameters: Parameters):
        """Create the manager and load data from files.

        Args:
            parameters: Paths to the JSON files and transfer limits.

        """
        self.parameters = parameters
        """Paths to the input data files."""

        self.apartments = {}
        """Apartments keyed by apartment ID."""

        self.tenants = {}
        """Tenants keyed by tenant ID."""

        self.transfers = []
        """Payments received from tenants."""

        self.bills = []
        """Bills charged to apartments."""

        self.tenants_blacklist = []
        """Tenants who are not allowed to rent."""

        self.apartment_events = []
        """Events recorded for apartments."""

        self.load_data()
        """Load data from JSON files specified in the parameters."""

    def load_data(self):
        """Load apartments, tenants, transfers, bills and blacklist from JSON.

        Called automatically in ``__init__``.
        """
        self.apartments = Apartment.from_json_file(self.parameters.apartments_json_path)
        self.tenants = Tenant.from_json_file(self.parameters.tenants_json_path)
        self.transfers = Transfer.from_json_file(self.parameters.transfers_json_path)
        self.bills = Bill.from_json_file(self.parameters.bills_json_path)
        self.tenants_blacklist = TenantBlacklistEntry.from_json_file(
            self.parameters.tenants_blacklist_json_path,
        )

    def load_additional_data(self):
        """Load apartment events from JSON (not loaded by default).

        Example:
            manager.load_additional_data()

        """
        self.apartment_events = ApartmentEvent.from_json_file(
            self.parameters.apartment_events_json_path,
        )

    def generate_apartment_events_report(
        self,
        apartment_key: str,
        only_unsolved: bool = True,
    ) -> list[ApartmentEvent]:
        """Return events for one apartment.

        Args:
            apartment_key: Apartment ID.
            only_unsolved: If True, skip events that are already solved.

        Returns:
            List of matching events.

        Raises:
            ValueError: If the apartment does not exist.

        Example:
            manager.generate_apartment_events_report("apart-polanka", only_unsolved=False)

        """
        if apartment_key not in self.apartments:
            raise ValueError("Apartment key does not exist")
        return [
            event
            for event in self.apartment_events
            if event.apartment == apartment_key
            and (not event.solved or not only_unsolved)
        ]

    def check_tenants_apartment_keys(self) -> bool:
        """Check that every tenant points to an existing apartment.

        Returns:
            True if all apartment keys are valid, otherwise False.

        """
        for tenant in self.tenants.values():
            if tenant.apartment not in self.apartments:
                return False
        return True

    def get_apartment(self, apartment_key: str) -> Apartment | None:
        """Return an apartment by its ID, or None if missing.

        Example:
            manager.get_apartment("apart-polanka")

        """
        return self.apartments.get(apartment_key, None)

    def get_apartment_costs(
        self,
        apartment_key: str,
        year: int = None,
        month: int = None,
    ) -> float | None:
        """Sum bills for an apartment, optionally for a given year/month.

        Args:
            apartment_key: Apartment ID.
            year: Settlement year (None = all years).
            month: Settlement month 1-12 (None = all months).

        Returns:
            Total cost in PLN, or None if the apartment does not exist.

        Raises:
            ValueError: If month is outside 1-12.

        Example:
            manager.get_apartment_costs("apart-polanka", 2025, 1)

        """
        if month is not None and (month < 1 or month > 12):
            raise ValueError("Month must be between 1 and 12")
        if apartment_key not in self.apartments:
            return None
        total_cost = 0.0
        for bill in self.bills:
            if (
                bill.apartment == apartment_key
                and (year is None or bill.settlement_year == year)
                and (month is None or bill.settlement_month == month)
            ):
                total_cost += bill.amount_pln
        return total_cost

    def get_settlement(
        self,
        apartment_key: str,
        year: int,
        month: int,
    ) -> ApartmentSettlement | None:
        """Create a monthly settlement for an apartment.

        Args:
            apartment_key: Apartment ID.
            year: Settlement year.
            month: Settlement month 1-12.

        Returns:
            ApartmentSettlement with the total due, or None if the apartment
            does not exist.

        Raises:
            ValueError: If month is outside 1-12.

        Example:
            manager.get_settlement("apart-polanka", 2025, 1)

        """
        if month < 1 or month > 12:
            raise ValueError("Month must be between 1 and 12")
        if apartment_key not in self.apartments:
            return None
        total_cost = self.get_apartment_costs(apartment_key, year, month)
        if total_cost is None:
            return None

        return ApartmentSettlement(
            key=f"{apartment_key}-{year}-{month}",
            apartment=apartment_key,
            year=year,
            month=month,
            total_due_pln=total_cost,
        )

    def create_tenants_settlements(
        self,
        apartment_settlement: ApartmentSettlement,
    ) -> list[TenantSettlement] | None:
        """Split an apartment settlement equally between its tenants.

        Args:
            apartment_settlement: Settlement from ``get_settlement``.

        Returns:
            One TenantSettlement per tenant, [] if nobody lives there,
            or None if the apartment does not exist.

        Raises:
            ValueError: If the settlement month is outside 1-12.

        Example:
            settlement = manager.get_settlement("apart-polanka", 2025, 1)
            manager.create_tenants_settlements(settlement)

        """
        if apartment_settlement.month < 1 or apartment_settlement.month > 12:
            raise ValueError("Month must be between 1 and 12")
        if apartment_settlement.apartment not in self.apartments:
            return None
        tenants_in_apartment = [
            tenant
            for tenant in self.tenants.values()
            if tenant.apartment == apartment_settlement.apartment
        ]
        if not tenants_in_apartment:
            return []

        return [
            TenantSettlement(
                tenant=tenant.name,
                apartment_settlement=apartment_settlement.key,
                month=apartment_settlement.month,
                year=apartment_settlement.year,
                total_due_pln=apartment_settlement.total_due_pln
                / len(tenants_in_apartment),
            )
            for tenant in tenants_in_apartment
        ]

    def get_debtors(self, apartment_key: str, year: int, month: int) -> list[str]:
        """Return names of tenants who paid less than their share.

        Args:
            apartment_key: Apartment ID.
            year: Settlement year.
            month: Settlement month 1-12.

        Returns:
            List of tenant names with unpaid balance.

        Raises:
            ValueError: If month is outside 1-12.

        Example:
            manager.get_debtors("apart-polanka", 2025, 1)

        """
        if month < 1 or month > 12:
            raise ValueError("Month must be between 1 and 12")
        output = []
        settlement = self.get_settlement(apartment_key, year, month)
        tenant_settlements = self.create_tenants_settlements(settlement)

        for tenant_settlement in tenant_settlements:
            tenant_transfers = [
                transfer
                for transfer in self.transfers
                if self.tenants[transfer.tenant].name == tenant_settlement.tenant
                and transfer.settlement_year == year
                and transfer.settlement_month == month
            ]
            total_paid = sum(
                transfer.amount_pln
                for transfer in tenant_transfers
                if transfer.settlement_year == year
                and transfer.settlement_month == month
            )
            if total_paid < tenant_settlement.total_due_pln:
                output.append(tenant_settlement.tenant)
        return output

    def calculate_tax(self, year: int, month: int, tax_rate: float) -> float:
        """Calculate tax from all transfers in a given month.

        Args:
            year: Settlement year.
            month: Settlement month.
            tax_rate: Tax rate as a fraction, e.g. 0.085 for 8.5%.

        Returns:
            Tax rounded to whole PLN.

        Example:
            manager.calculate_tax(2025, 1, 0.085)

        """
        total_income = sum(
            transfer.amount_pln
            for transfer in self.transfers
            if transfer.settlement_year == year and transfer.settlement_month == month
        )
        return round(total_income * tax_rate, 0)

    def check_deposits(self) -> float:
        """Compare paid deposits with required deposits.

        Returns:
            Paid minus required (negative = missing deposit money).

        Example:
            manager.check_deposits()

        """
        total_deposits = 0.0
        total_due = 0.0
        for _, tenant in self.tenants.items():
            total_deposits += sum(
                transfer.amount_pln
                for transfer in self.transfers
                if self.tenants[transfer.tenant].name == tenant.name
                and transfer.type == "deposit"
            )
            total_due += tenant.deposit_pln

        return total_deposits - total_due

    def get_annual_balance(self, year: int) -> float:
        """Return income from transfers minus bills for a given year.

        Args:
            year: Settlement year.

        Returns:
            Annual balance in PLN.

        Example:
            manager.get_annual_balance(2025)

        """
        total_income = sum(
            transfer.amount_pln
            for transfer in self.transfers
            if transfer.settlement_year == year
        )
        total_due = sum(
            bill.amount_pln for bill in self.bills if bill.settlement_year == year
        )
        return total_income - total_due

    def has_any_bills(self, apartment_key: str, year: int, month: int) -> bool:
        """Check if an apartment has any bills in a given month.

        Args:
            apartment_key: Apartment ID.
            year: Settlement year.
            month: Settlement month 1-12.

        Raises:
            ValueError: If month is outside 1-12 or the apartment does not exist.

        Example:
            manager.has_any_bills("apart-polanka", 2025, 1)

        """
        if month < 1 or month > 12:
            raise ValueError("Month must be between 1 and 12")
        if apartment_key not in self.apartments:
            raise ValueError("Apartment key does not exist")
        return any(
            bill
            for bill in self.bills
            if bill.apartment == apartment_key
            and bill.settlement_year == year
            and bill.settlement_month == month
        )

    def check_transfers_amount_range(self) -> bool:
        """Check that every transfer is within the limits from parameters.

        Limits: ``max_transfer_pln`` for payments, ``max_refund_pln``
        for refunds (negative amounts).

        Returns:
            True if all transfers are within range, otherwise False.

        """
        for transfer in self.transfers:
            if (
                transfer.amount_pln > self.parameters.max_transfer_pln
                or transfer.amount_pln < -self.parameters.max_refund_pln
            ):
                return False
        return True

    def check_tenant_blacklist(self, tenant_name: str) -> bool:
        """Return True if the tenant is on the blacklist.

        Example:
            manager.check_tenant_blacklist("Jan Nowak")

        """
        return any(
            entry for entry in self.tenants_blacklist if entry.tenant == tenant_name
        )

    def check_transfers_tenant(self) -> bool:
        """Check that every transfer has a known tenant and fits their agreement.

        Only the year is compared with the agreement dates.

        Returns:
            True if all transfers are valid, otherwise False.

        """
        for transfer in self.transfers:
            if transfer.tenant not in self.tenants:
                return False
            if (
                transfer.settlement_year is not None
                and transfer.settlement_month is not None
            ):
                agreement_from = self.tenants[transfer.tenant].date_agreement_from
                agreement_from = datetime.strptime(agreement_from, "%Y-%m-%d").date()
                agreement_to = self.tenants[transfer.tenant].date_agreement_to
                agreement_to = datetime.strptime(agreement_to, "%Y-%m-%d").date()
                if (transfer.settlement_year < agreement_from.year) or (
                    transfer.settlement_year > agreement_to.year
                ):
                    return False

        return True
