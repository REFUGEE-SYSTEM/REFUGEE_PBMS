from odoo import fields, models

GENDER_SELECTION = [
    ("MALE", "Male"),
    ("FEMALE", "Female"),
]

COUNTRY_SELECTION = [
    ("SSD", "South Sudan"),
    ("COD", "Democratic Republic of the Congo"),
    ("SOM", "Somalia"),
    ("BDI", "Burundi"),
    ("ETH", "Ethiopia"),
    ("ERI", "Eritrea"),
    ("SDN", "Sudan"),
    ("UGA", "Uganda"),
    ("KEN", "Kenya"),
    ("RWA", "Rwanda"),
    ("TZA", "Tanzania"),
    ("YEM", "Yemen"),
    ("SYR", "Syria"),
    ("DJI", "Djibouti"),
]

NATIONALITY_SELECTION = COUNTRY_SELECTION + [
    ("STATELESS", "Stateless"),
    ("UNDETERMINED", "Undetermined"),
]

COUNTRY_OF_ORIGIN_SELECTION = COUNTRY_SELECTION + [
    ("OTHER", "Other"),
]

LEGAL_STATUS_SELECTION = [
    ("RECOGNISED_REFUGEE", "Recognised refugee"),
    ("ASYLUM_SEEKER_LODGED", "Asylum-seeker - application lodged"),
    ("ASYLUM_SEEKER_PENDING_INTERVIEW", "Asylum-seeker - pending interview"),
    ("ASYLUM_SEEKER_PENDING_APPEAL", "Asylum-seeker - pending appeal"),
    ("REJECTED", "Rejected"),
    ("EXCLUDED", "Excluded"),
    ("HOST_COMMUNITY", "Host community member (not applicable)"),
]

SECURITY_SCREENING_SELECTION = [
    ("CLEARED", "Cleared"),
    ("PENDING", "Pending"),
    ("REFERRED", "Referred"),
]

PRESENCE_STATUS_SELECTION = [
    ("PRESENT", "Present"),
    ("TEMPORARILY_ABSENT", "Temporarily absent"),
    ("LEFT", "Left"),
    ("DECEASED", "Deceased"),
]

UNACCOMPANIED_SEPARATED_SELECTION = [
    ("NO", "No"),
    ("UNACCOMPANIED", "Unaccompanied"),
    ("SEPARATED", "Separated"),
]

MARITAL_STATUS_SELECTION = [
    ("SINGLE", "Single"),
    ("MARRIED", "Married"),
    ("DIVORCED", "Divorced"),
    ("SEPARATED", "Separated"),
    ("WIDOWED", "Widowed"),
    ("ENGAGED", "Engaged"),
]

EDUCATION_LEVEL_SELECTION = [
    ("ILLITERATE", "Illiterate"),
    ("CAN_READ_AND_WRITE", "Can read and write"),
    ("NON_FORMAL", "Non-formal education"),
    ("NEVER_ATTEND", "Never attended"),
    ("BASIC", "Basic"),
    ("PRIMARY", "Primary"),
    ("INTERMEDIARY", "Intermediary"),
    ("SECONDARY", "Secondary"),
    ("TERTIARY", "Tertiary"),
    ("HIGHER_EDUCATION", "Higher education"),
]

RELIGION_SELECTION = [
    ("CHRISTIANITY", "Christianity"),
    ("ISLAM", "Islam"),
    ("TRADITIONAL", "Traditional / Indigenous Beliefs"),
    ("HINDUISM", "Hinduism"),
    ("BUDDHISM", "Buddhism"),
    ("OTHER", "Other"),
    ("NONE", "No Religion"),
    ("PREFER_NOT_TO_SAY", "Prefer Not to Say"),
]

RECORD_STATUS_SELECTION = [
    ("ACTIVE", "Active"),
    ("INACTIVE", "Inactive"),
    ("SUSPENDED", "Suspended"),
    ("CLOSED", "Closed"),
]

EXIT_REASON_SELECTION = [
    ("GRADUATED", "Graduated"),
    ("RELOCATED", "Relocated"),
    ("REPATRIATED", "Repatriated"),
    ("RESETTLED", "Resettled"),
    ("DECEASED", "Deceased"),
    ("INACTIVE", "Inactive"),
    ("INELIGIBLE", "Ineligible"),
]

WASHINGTON_GROUP_SELECTION = [
    ("NO_DIFFICULTY", "No difficulty"),
    ("SOME_DIFFICULTY", "Some difficulty"),
    ("A_LOT_OF_DIFFICULTY", "A lot of difficulty"),
    ("CANNOT_DO_AT_ALL", "Cannot do at all"),
]

LANGUAGE_SELECTION = [
    ("JUBA_ARABIC", "Juba Arabic"),
    ("BARI", "Bari"),
    ("DINKA", "Dinka"),
    ("NUER", "Nuer"),
    ("KISWAHILI", "Kiswahili"),
    ("LINGALA", "Lingala"),
    ("KINYARWANDA", "Kinyarwanda"),
    ("FRENCH", "French"),
    ("ARABIC", "Arabic"),
    ("ENGLISH", "English"),
    ("SOMALI", "Somali"),
    ("TIGRINYA", "Tigrinya"),
]

DUPLICATE_CHECK_SELECTION = [
    ("UNIQUE", "Unique"),
    ("POSSIBLE_DUPLICATE", "Possible duplicate"),
    ("CONFIRMED_DUPLICATE", "Confirmed duplicate"),
]

AUTH_RESULT_SELECTION = [
    ("FINGERPRINT_OK", "Fingerprint OK"),
    ("IRIS_OK", "Iris OK"),
    ("MANUAL_OVERRIDE", "Manual override"),
    ("FAILED", "Failed"),
]


class G2PRegisterRefugees(models.Model):
    _name = "g2p.register.refugees"
    _table = "g2p_register_refugees"
    _auto = False
    _description = "Refugee Register (PBMS Metadata)"

    internal_record_id = fields.Char(string="Internal Record ID")
    functional_record_id = fields.Char(string="Functional Record ID")
    foundational_id = fields.Char(string="Foundational ID")
    record_name = fields.Char(string="Full Name")
    first_name = fields.Char(string="First Name")
    middle_name = fields.Char(string="Middle Name")
    last_name = fields.Char(string="Last Name")
    gender = fields.Selection(selection=GENDER_SELECTION, string="Gender")
    birth_date = fields.Date(string="Birth Date")
    is_birth_date_estimated = fields.Boolean(string="Birth Date Estimated")
    place_of_birth = fields.Char(string="Place of Birth")
    nationality = fields.Selection(selection=NATIONALITY_SELECTION, string="Nationality")
    country_of_origin = fields.Selection(
        selection=COUNTRY_OF_ORIGIN_SELECTION, string="Country of Origin"
    )
    legal_status = fields.Selection(selection=LEGAL_STATUS_SELECTION, string="Legal Status")
    rsd_application_date = fields.Date(string="RSD Application Date")
    security_screening_status = fields.Selection(
        selection=SECURITY_SCREENING_SELECTION, string="Security Screening Status"
    )
    presence_status = fields.Selection(
        selection=PRESENCE_STATUS_SELECTION, string="Presence Status"
    )
    unaccompanied_separated_status = fields.Selection(
        selection=UNACCOMPANIED_SEPARATED_SELECTION,
        string="Unaccompanied/Separated Status",
    )
    marital_status = fields.Selection(
        selection=MARITAL_STATUS_SELECTION, string="Marital Status"
    )
    occupation = fields.Char(string="Occupation")
    income_level = fields.Char(string="Income Level")
    language_code = fields.Selection(selection=LANGUAGE_SELECTION, string="Language")
    education_level = fields.Selection(
        selection=EDUCATION_LEVEL_SELECTION, string="Education Level"
    )
    highest_education_level = fields.Selection(
        selection=EDUCATION_LEVEL_SELECTION, string="Highest Education Level"
    )
    religion = fields.Selection(selection=RELIGION_SELECTION, string="Religion")
    record_status = fields.Selection(
        selection=RECORD_STATUS_SELECTION, string="Record Status"
    )
    lifecycle_status = fields.Selection(
        selection=RECORD_STATUS_SELECTION, string="Lifecycle Status"
    )
    arrival_date = fields.Date(string="Arrival Date")
    registration_date = fields.Date(string="Registration Date")
    enrolment_date = fields.Date(string="Enrolment Date")
    exit_date = fields.Date(string="Exit Date")
    exit_reason = fields.Selection(selection=EXIT_REASON_SELECTION, string="Exit Reason")
    duplicate_check_result = fields.Selection(
        selection=DUPLICATE_CHECK_SELECTION, string="Duplicate Check Result"
    )
    auth_result = fields.Selection(selection=AUTH_RESULT_SELECTION, string="Auth Result")
    address_line_1 = fields.Char(string="Address Line 1")
    address_line_2 = fields.Char(string="Address Line 2")
    postal_code = fields.Char(string="Postal Code")
    country_code = fields.Selection(selection=COUNTRY_SELECTION, string="Country Code")

    # Washington Group disability & medical fields
    wg_seeing = fields.Selection(selection=WASHINGTON_GROUP_SELECTION, string="WG Seeing")
    wg_hearing = fields.Selection(selection=WASHINGTON_GROUP_SELECTION, string="WG Hearing")
    wg_walking = fields.Selection(selection=WASHINGTON_GROUP_SELECTION, string="WG Walking")
    wg_remembering = fields.Selection(
        selection=WASHINGTON_GROUP_SELECTION, string="WG Remembering"
    )
    wg_self_care = fields.Selection(
        selection=WASHINGTON_GROUP_SELECTION, string="WG Self Care"
    )
    wg_communicating = fields.Selection(
        selection=WASHINGTON_GROUP_SELECTION, string="WG Communicating"
    )
    has_serious_medical_condition = fields.Boolean(string="Has Serious Medical Condition")
    programmes_enrolled = fields.Char(string="Programmes Enrolled")
