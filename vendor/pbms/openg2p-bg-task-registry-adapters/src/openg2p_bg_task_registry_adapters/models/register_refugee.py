from openg2p_pbms_models.models import G2PRegistry
from sqlalchemy import Boolean, Date, Float, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column


class G2PRegisterRefugee(G2PRegistry):
    __tablename__ = "g2p_register_refugees"

    functional_record_id: Mapped[str] = mapped_column(String, nullable=True)
    foundational_id: Mapped[str] = mapped_column(String, nullable=True)
    record_name: Mapped[str] = mapped_column(String, nullable=True)
    first_name: Mapped[str] = mapped_column(String, nullable=True)
    middle_name: Mapped[str] = mapped_column(String, nullable=True)
    last_name: Mapped[str] = mapped_column(String, nullable=True)
    gender: Mapped[str] = mapped_column(String, nullable=True)
    birth_date: Mapped[Date] = mapped_column(Date, nullable=True)
    age: Mapped[int] = mapped_column(Integer, nullable=True)
    nationality: Mapped[str] = mapped_column(String, nullable=True)
    country_of_origin: Mapped[str] = mapped_column(String, nullable=True)
    legal_status: Mapped[str] = mapped_column(String, nullable=True)
    presence_status: Mapped[str] = mapped_column(String, nullable=True)
    record_status: Mapped[str] = mapped_column(String, nullable=True)
    arrival_date: Mapped[Date] = mapped_column(Date, nullable=True)
    address_line_1: Mapped[str] = mapped_column(String, nullable=True)
    address_line_2: Mapped[str] = mapped_column(String, nullable=True)
    postal_code: Mapped[str] = mapped_column(String, nullable=True)
    country_code: Mapped[str] = mapped_column(String, nullable=True)

    # Additional Registry & Legacy fields
    given_name: Mapped[str] = mapped_column(String, nullable=True)
    prefix: Mapped[str] = mapped_column(String, nullable=True)
    suffix: Mapped[str] = mapped_column(String, nullable=True)
    is_birth_date_estimated: Mapped[bool] = mapped_column(Boolean, nullable=True)
    place_of_birth: Mapped[str] = mapped_column(String, nullable=True)
    rsd_application_date: Mapped[Date] = mapped_column(Date, nullable=True)
    security_screening_status: Mapped[str] = mapped_column(String, nullable=True)
    unaccompanied_separated_status: Mapped[str] = mapped_column(String, nullable=True)
    marital_status: Mapped[str] = mapped_column(String, nullable=True)
    occupation: Mapped[str] = mapped_column(String, nullable=True)
    income_level: Mapped[str] = mapped_column(String, nullable=True)
    language_code: Mapped[str] = mapped_column(String, nullable=True)
    education_level: Mapped[str] = mapped_column(String, nullable=True)
    highest_education_level: Mapped[str] = mapped_column(String, nullable=True)
    religion: Mapped[str] = mapped_column(String, nullable=True)
    lifecycle_status: Mapped[str] = mapped_column(String, nullable=True)
    registration_date: Mapped[Date] = mapped_column(Date, nullable=True)
    enrolment_date: Mapped[Date] = mapped_column(Date, nullable=True)
    exit_date: Mapped[Date] = mapped_column(Date, nullable=True)
    exit_reason: Mapped[str] = mapped_column(String, nullable=True)
    duplicate_check_result: Mapped[str] = mapped_column(String, nullable=True)
    auth_result: Mapped[str] = mapped_column(String, nullable=True)
    fathers_name: Mapped[str] = mapped_column(String, nullable=True)
    mothers_name: Mapped[str] = mapped_column(String, nullable=True)
    last_occupation: Mapped[str] = mapped_column(String, nullable=True)
    languages_known: Mapped[list] = mapped_column(JSONB, nullable=True)
    child_count: Mapped[int] = mapped_column(Integer, nullable=True)

    # Washington Group disability & medical fields
    wg_seeing: Mapped[str] = mapped_column(String, nullable=True)
    wg_hearing: Mapped[str] = mapped_column(String, nullable=True)
    wg_walking: Mapped[str] = mapped_column(String, nullable=True)
    wg_remembering: Mapped[str] = mapped_column(String, nullable=True)
    wg_self_care: Mapped[str] = mapped_column(String, nullable=True)
    wg_communicating: Mapped[str] = mapped_column(String, nullable=True)
    has_serious_medical_condition: Mapped[bool] = mapped_column(Boolean, nullable=True)
    programmes_enrolled: Mapped[list] = mapped_column(JSONB, nullable=True)

    # Settlement & Geo fields
    current_region: Mapped[str] = mapped_column(String, nullable=True)
    current_settlement: Mapped[str] = mapped_column(String, nullable=True)
    latitude: Mapped[float] = mapped_column(Float, nullable=True)
    longitude: Mapped[float] = mapped_column(Float, nullable=True)
    altitude: Mapped[float] = mapped_column(Float, nullable=True)
    plus_code: Mapped[str] = mapped_column(String, nullable=True)
    geo_lowest_level_value_id: Mapped[str] = mapped_column(String, nullable=True)

    # Consent fields
    informed_consent_given: Mapped[bool] = mapped_column(Boolean, nullable=True)
    informed_consent_date: Mapped[Date] = mapped_column(Date, nullable=True)
    partner_data_sharing_consent: Mapped[list] = mapped_column(JSONB, nullable=True)
    consent_document_id: Mapped[str] = mapped_column(String, nullable=True)

    # Household Details fields
    has_household: Mapped[bool] = mapped_column(Boolean, nullable=True)
    household_size: Mapped[int] = mapped_column(Integer, nullable=True)
    number_of_males: Mapped[int] = mapped_column(Integer, nullable=True)
    number_of_females: Mapped[int] = mapped_column(Integer, nullable=True)
    number_of_children_under_18: Mapped[int] = mapped_column(Integer, nullable=True)
    is_head_of_household: Mapped[bool] = mapped_column(Boolean, nullable=True)
    relationship_to_head: Mapped[str] = mapped_column(String, nullable=True)
    household_phone: Mapped[str] = mapped_column(String, nullable=True)
    household_address: Mapped[str] = mapped_column(String, nullable=True)

    # Record link & status metadata
    link_internal_record_id: Mapped[str] = mapped_column(String, nullable=True)
    link_foundational_id: Mapped[str] = mapped_column(String, nullable=True)
    record_status_reason: Mapped[str] = mapped_column(String, nullable=True)
