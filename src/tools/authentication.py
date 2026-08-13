from src.repositories.customer_repository import CustomerRepository


def authenticate_customer(repository: CustomerRepository, cpf: str, birth_date: str):
    """Authenticate deterministically against the customer repository."""
    return repository.authenticate(cpf, birth_date)
