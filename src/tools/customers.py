from src.repositories.customer_repository import CustomerRepository


def get_customer(repository: CustomerRepository, cpf: str):
    return repository.find_by_cpf(cpf)
