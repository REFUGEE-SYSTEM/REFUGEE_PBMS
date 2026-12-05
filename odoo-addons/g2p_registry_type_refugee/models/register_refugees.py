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

WASHINGTON_GROUP_SELECTION = [
    ("NO_DIFFICULTY", "No difficulty"),
    ("SOME_DIFFICULTY", "Some difficulty"),
    ("A_LOT_OF_DIFFICULTY", "A lot of difficulty"),
    ("CANNOT_DO_AT_ALL", "Cannot do at all"),
]

REGION_SELECTION = [
    ("CENTRAL", "Central"),
    ("EASTERN", "Eastern"),
    ("NORTHERN", "Northern"),
    ("WESTERN", "Western"),
]

HOUSEHOLD_RELATIONSHIP_SELECTION = [
    ("SPOUSE", "Spouse"),
    ("CHILD", "Child"),
    ("PARENT", "Parent"),
    ("SIBLING", "Sibling"),
    ("GRANDPARENT", "Grandparent"),
    ("OTHER_RELATIVE", "Other relative"),
    ("NON_RELATIVE", "Non-relative"),
]


class G2PRegisterRefugees(models.Model):
    _name = "g2p.register.refugees"
    _table = "g2p_register_refugees"
    _auto = False
    _description = "Refugee Register (PBMS Metadata)"

    # Personal Information
    last_name = fields.Char(string="Surname / Family Name")
    given_name = fields.Char(string="Given Name(s)")
    gender = fields.Selection(selection=GENDER_SELECTION, string="Gender")
    is_birth_date_estimated = fields.Boolean(string="Date of Birth Is Estimated?")
    birth_date = fields.Date(string="Date of Birth")
    age = fields.Integer(string="Age")
    place_of_birth = fields.Char(string="Place of Birth")
    marital_status = fields.Selection(
        selection=MARITAL_STATUS_SELECTION, string="Marital Status"
    )
    country_of_origin = fields.Selection(
        selection=COUNTRY_OF_ORIGIN_SELECTION, string="Country of Origin"
    )
    nationality = fields.Selection(
        selection=NATIONALITY_SELECTION, string="Nationality / Citizenship"
    )
    languages_known = fields.Char(string="Preferred Language(s)")
    arrival_date = fields.Date(string="Arrival Date in Uganda")
    current_region = fields.Selection(
        selection=REGION_SELECTION, string="Current Region"
    )
    current_settlement = fields.Char(string="Current Settlement")
    record_image_document_id = fields.Char(string="Photo")

    # Household Details
    has_household = fields.Boolean(string="Part of a household?")
    household_size = fields.Integer(string="Household Size")
    number_of_males = fields.Integer(string="Number of Males")
    number_of_females = fields.Integer(string="Number of Females")
    number_of_children_under_18 = fields.Integer(
        string="Number of Children Under 18"
    )
    is_head_of_household = fields.Boolean(string="Head of Household?")
    relationship_to_head = fields.Selection(
        selection=HOUSEHOLD_RELATIONSHIP_SELECTION, string="Relationship to Head"
    )
    household_phone = fields.Char(string="Household Phone")
    household_address = fields.Char(
        string="Household Address (Current Address or Settlement)"
    )

    # Legal Status
    legal_status = fields.Selection(
        selection=LEGAL_STATUS_SELECTION, string="Legal Status"
    )
    rsd_application_date = fields.Date(string="RSD Application Date")
    security_screening_status = fields.Selection(
        selection=SECURITY_SCREENING_SELECTION, string="Security Screening Cleared?"
    )

    # Protection / UASC
    unaccompanied_separated_status = fields.Selection(
        selection=UNACCOMPANIED_SEPARATED_SELECTION,
        string="Unaccompanied or Separated Child",
    )
    child_count = fields.Integer(string="Child Count")

    # Health & Disability (Washington Group)
    wg_seeing = fields.Selection(
        selection=WASHINGTON_GROUP_SELECTION, string="Difficulty Seeing"
    )
    wg_hearing = fields.Selection(
        selection=WASHINGTON_GROUP_SELECTION, string="Difficulty Hearing"
    )
    wg_walking = fields.Selection(
        selection=WASHINGTON_GROUP_SELECTION, string="Difficulty Walking / Climbing"
    )
    wg_remembering = fields.Selection(
        selection=WASHINGTON_GROUP_SELECTION,
        string="Difficulty Remembering / Concentrating",
    )
    wg_self_care = fields.Selection(
        selection=WASHINGTON_GROUP_SELECTION, string="Difficulty with Self-Care"
    )
    wg_communicating = fields.Selection(
        selection=WASHINGTON_GROUP_SELECTION, string="Difficulty Communicating"
    )
    has_serious_medical_condition = fields.Boolean(
        string="Serious Medical Condition / Chronic Illness"
    )

    # Consent
    informed_consent_given = fields.Boolean(string="Informed Consent Given")
    informed_consent_date = fields.Date(string="Informed Consent Date")
    partner_data_sharing_consent = fields.Char(
        string="Consent for Data Sharing with Partners"
    )
    consent_document_id = fields.Char(string="Consent Document")
