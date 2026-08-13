from dataclasses import dataclass
import logging

from src.exceptions.domain_exceptions import InvalidCreditAmountError
from src.repositories.credit_request_repository import CreditRequestRepository
from src.repositories.customer_repository import CustomerRepository
from src.repositories.score_limit_repository import ScoreLimitRepository
from src.security.auth_context import AuthenticatedCustomerContext, require_auth_context

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CreditDecision:
    approved: bool
    status: str
    current_limit: float
    requested_limit: float
    maximum_allowed: float
    score: int
    request_id: str


class CreditService:
    def __init__(
        self,
        customers: CustomerRepository,
        requests: CreditRequestRepository,
        score_limits: ScoreLimitRepository,
    ):
        self.customers = customers
        self.requests = requests
        self.score_limits = score_limits

    def get_current_credit_limit(self, context: AuthenticatedCustomerContext) -> float:
        cpf = require_auth_context(context)
        return float(self.customers.find_by_cpf(cpf)["limite_credito"])

    def process_credit_limit_request(
        self, context: AuthenticatedCustomerContext, requested_limit: float
    ) -> CreditDecision:
        cpf = require_auth_context(context)
        customer = self.customers.find_by_cpf(cpf)
        current_limit = float(customer["limite_credito"])
        requested_limit = float(requested_limit)
        if requested_limit <= current_limit:
            raise InvalidCreditAmountError("O novo limite deve ser maior que o limite atual.")

        request = self.requests.create(cpf, current_limit, requested_limit)
        logger.info("credit_request_created")
        score = int(customer["score"])
        maximum_allowed = self.score_limits.get_max_limit_for_score(score)
        approved = requested_limit <= maximum_allowed
        status = "aprovado" if approved else "rejeitado"
        self.requests.update_status(request["request_id"], status)
        if approved:
            self.customers.update_credit_limit(cpf, requested_limit)
            logger.info("credit_request_approved")
        else:
            logger.info("credit_request_rejected")
        return CreditDecision(
            approved=approved,
            status=status,
            current_limit=current_limit,
            requested_limit=requested_limit,
            maximum_allowed=maximum_allowed,
            score=score,
            request_id=request["request_id"],
        )
