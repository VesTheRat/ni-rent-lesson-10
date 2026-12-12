"""
Manager class for handling apartment management operations.
"""

from typing import List
from datetime import datetime

from src.models import (
    Apartment,
    Bill,
    Parameters,
    Tenant,
    ApartmentEvent,
    TenantBlacklistEntry,
    TenantSettlement,
    Transfer,
    ApartmentSettlement,
)


class Manager:
    """
    Manager class responsible for loading data and providing methods
    to manage apartments, tenants, transfers, bills, and apartment events.
    Attributes
    ----------
    parameters : Parameters
        Configuration object containing file paths and validation thresholds
        (such as max transfer/refund limits).
    apartments : dict[str, Apartment]
        Mapping of apartment keys to Apartment instances.
    tenants : dict[str, Tenant]
        Mapping of tenant keys/identifiers to Tenant instances.
    transfers : list[Transfer]
        List of financial transfer records.
    bills : list[Bill]
        List of utility and apartment bill records.
    tenants_blacklist : list[TenantBlacklistEntry]
        List of blacklisted tenant entries.
    apartment_events : list[ApartmentEvent]
        List of events associated with apartments.
    """

    def __init__(self, parameters: Parameters):
        """Initialize the Manager instance and load primary data files.

        Parameters
        ----------
        parameters : Parameters
            Configuration object providing paths to JSON data files and
            transfer/refund limits.
        """
        self.parameters = parameters

        self.apartments = {}
        self.tenants = {}
        self.transfers = []
        self.bills = []
        self.tenants_blacklist = []
        self.apartment_events = []

        self.load_data()

    def load_data(self):
        """Load data from JSON files specified in the parameters."""
        self.apartments = Apartment.from_json_file(self.parameters.apartments_json_path)
        self.tenants = Tenant.from_json_file(self.parameters.tenants_json_path)
        self.transfers = Transfer.from_json_file(self.parameters.transfers_json_path)
        self.bills = Bill.from_json_file(self.parameters.bills_json_path)
        self.tenants_blacklist = TenantBlacklistEntry.from_json_file(
            self.parameters.tenants_blacklist_json_path
        )

    def load_additional_data(self):
        """Load additional data such as apartment events from JSON files."""
        self.apartment_events = ApartmentEvent.from_json_file(
            self.parameters.apartment_events_json_path
        )

    def generate_apartment_events_report(
        self, apartment_key: str, only_unsolved: bool = True
    ) -> List[ApartmentEvent]:
        """Generate a report of apartment events for a given apartment key.
        Parameters
        ----------
        apartment_key : str
            Key identifying the target apartment.
        only_unsolved : bool, optional
            Whether to include only unsolved events (default is True).

        Returns
        -------
        List[ApartmentEvent]
            Matching apartment events for the given key.

        Raises
        ------
        ValueError
            If apartment_key does not exist in self.apartments.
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
        """Check if all tenants have valid apartment keys that exist in the apartments data.

        Returns
        -------
        bool
            True if every tenant references an existing apartment key, False
            otherwise.
        """
        for tenant in self.tenants.values():
            if tenant.apartment not in self.apartments:
                return False
        return True

    def get_apartment(self, apartment_key: str) -> Apartment | None:
        """Get an apartment by its key.

        Parameters
        ----------
        apartment_key : str
            Key identifying the requested apartment.

        Returns
        -------
        Apartment or None
            Matching Apartment instance or None if not found.

        Example
        -------
            >>> manager = Manager(Parameters())
            >>> manager.get_apartment("apt-1")
        """
        return self.apartments.get(apartment_key, None)

    def get_apartment_costs(
        self, apartment_key: str, year: int = None, month: int = None
    ) -> float | None:
        """Calculate the total costs for a given apartment, optionally filtered by year/month.

        Parameters
        ----------
        apartment_key : str
            Key identifying the target apartment.
        year : int, optional
            Settlement year filter (default is None).
        month : int, optional
            Settlement month filter in range 1-12 (default is None).

        Returns
        -------
        float or None
            Sum of matching bill amounts in PLN, or None if apartment_key does
            not exist.

        Raises
        ------
        ValueError
            If month is provided and is outside the 1-12 range.

        Example
        -------
            >>> manager = Manager(Parameters())
            >>> manager.get_apartment_costs("apt-1", year=2023, month=5)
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
        self, apartment_key: str, year: int, month: int
    ) -> ApartmentSettlement | None:
        """Get the apartment settlement for a given apartment key, year, and month.

        Parameters
        ----------
        apartment_key : str
            Key identifying the target apartment.
        year : int
            Settlement year.
        month : int
            Settlement month (1-12).

        Returns
        -------
        ApartmentSettlement or None
            Created settlement object, or None if apartment_key does not exist.

        Raises
        ------
        ValueError
            If month is outside the 1-12 range.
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
        self, apartment_settlement: ApartmentSettlement
    ) -> List[TenantSettlement] | None:
        """Create tenant settlements based on the apartment settlement.

        Splits the apartment's total_due_pln equally among tenants assigned to
        that apartment.

        Parameters
        ----------
        apartment_settlement : ApartmentSettlement
            Source apartment settlement to split among tenants.

        Returns
        -------
        List[TenantSettlement] or None
            List of per-tenant settlements, an empty list if the apartment has
            no tenants, or None if the apartment key is missing.

        Raises
        ------
        ValueError
            If apartment_settlement.month is outside the 1-12 range.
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

    def get_debtors(self, apartment_key: str, year: int, month: int) -> List[str]:
        """Get a list of tenant names (debtors) for a given apartment key, year, and month.

        Compares transfers recorded for the given settlement period against each
        tenant's equal share of the apartment settlement.

        Parameters
        ----------
        apartment_key : str
            Key identifying the target apartment.
        year : int
            Settlement year.
        month : int
            Settlement month (1-12).

        Returns
        -------
        List[str]
            Names of tenants whose paid amount for the period is lower than
            their due share.

        Raises
        ------
        ValueError
            If month is outside the 1-12 range.

        Example
        -------
            >>> manager = Manager(Parameters())
            >>> manager.get_debtors("apt-1", 2023, 5)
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
        """Calculate the tax amount based on the total income from transfers.

        Parameters
        ----------
        year : int
            Settlement year of transfers to include.
        month : int
            Settlement month of transfers to include.
        tax_rate : float
            Tax rate multiplier (e.g., 0.085 for 8.5%).

        Returns
        -------
        float
            Total income for the period multiplied by tax_rate, rounded to the
            nearest integer value.
        """
        total_income = sum(
            transfer.amount_pln
            for transfer in self.transfers
            if transfer.settlement_year == year and transfer.settlement_month == month
        )
        return round(total_income * tax_rate, 0)

    def check_deposits(self) -> float:
        """Check if the total deposits from tenants cover the total due amounts.

        Sums transfers with type 'deposit' and subtracts the sum of expected
        deposit_pln across all tenants.

        Returns
        -------
        float
            Difference between received deposit transfers and total expected
            deposits (positive means surplus, negative means deficit).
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
        """Calculate the annual balance for a given year based on transfers and bills.

        Parameters
        ----------
        year : int
            The year for which to calculate the balance.

        Returns
        -------
        float
            The annual balance (total transfers minus total bills for the year).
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
        """Check if there are any bills for a given apartment key, year, and month.

        Parameters
        ----------
        apartment_key : str
            Key identifying the target apartment.
        year : int
            Settlement year.
        month : int
            Settlement month (1-12).

        Returns
        -------
        bool
            True if at least one matching bill exists, False otherwise.

        Raises
        ------
        ValueError
            If month is outside the 1-12 range or apartment_key does not exist
            in self.apartments.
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
        """Check if all transfers have amounts within the specified range in parameters.

        Validates each transfer against max_transfer_pln and
        -max_refund_pln in self.parameters.

        Returns
        -------
        bool
            True if all transfers fall within allowed bounds, False otherwise.
        """
        for transfer in self.transfers:
            if (
                transfer.amount_pln > self.parameters.max_transfer_pln
                or transfer.amount_pln < -self.parameters.max_refund_pln
            ):
                return False
        return True

    def check_tenant_blacklist(self, tenant_name: str) -> bool:
        """Check if a tenant is in the blacklist.

        Parameters
        ----------
        tenant_name : str
            Name of the tenant to look up in the blacklist.

        Returns
        -------
        bool
            True if an entry matching tenant_name is found, False otherwise.
        """
        return any(
            entry for entry in self.tenants_blacklist if entry.tenant == tenant_name
        )

    def check_transfers_tenant(self) -> bool:
        """Check if all transfers are associated with valid tenants and their agreement dates.

        Verifies that each transfer's tenant key exists in self.tenants and
        that its settlement_year falls within the tenant's agreement year range
        when settlement dates are present.

        Returns
        -------
        bool
            True if all transfers reference known tenants within their agreement
            years, False otherwise.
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
