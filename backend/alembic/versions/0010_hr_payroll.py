"""Add tenant-scoped HR, attendance, leave, and payroll tables."""
from typing import Sequence, Union

from alembic import op

from app.models.hr import (
    Attendance, Department, Employee, EmployeeHistory, EmployeeLoan, LeaveRequest,
    LeaveType, PayrollLine, PayrollRun, SalaryStructure,
)

revision: str = "0010_hr_payroll"
down_revision: Union[str, None] = "0009_accounting_controls"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

HR_TABLES = [
    Department.__table__, Employee.__table__, EmployeeHistory.__table__,
    Attendance.__table__, LeaveType.__table__, LeaveRequest.__table__,
    SalaryStructure.__table__, PayrollRun.__table__, PayrollLine.__table__,
    EmployeeLoan.__table__,
]


def upgrade() -> None:
    bind = op.get_bind()
    # Metadata create_all checks each table and retains every existing application table.
    Department.metadata.create_all(bind=bind, tables=HR_TABLES, checkfirst=True)


def downgrade() -> None:
    bind = op.get_bind()
    Department.metadata.drop_all(bind=bind, tables=list(reversed(HR_TABLES)), checkfirst=True)
