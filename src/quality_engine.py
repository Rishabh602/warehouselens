

# Simple guardrail keywords for blocking unsafe or irrelevant questions
BLOCKED_KEYWORDS = [
    "password",
    "hack",
    "secret key",
    "api key",
    "personal address",
    "private employee data",
    "salary of employee",
    "bank account",
    "medical record"
]


# Check whether user question is safe and in project scope
def validate_question(user_question):
    # Convert question to lowercase for keyword checks
    question_lower = user_question.lower()

    # Block unsafe or sensitive requests
    for keyword in BLOCKED_KEYWORDS:
        if keyword in question_lower:
            return {
                "is_valid": False,
                "reason": f"Blocked due to sensitive or unsafe keyword: {keyword}"
            }

    # Block very short empty questions
    if len(user_question.strip()) < 3:
        return {
            "is_valid": False,
            "reason": "Question is too short."
        }

    # Allow question if no issues found
    return {
        "is_valid": True,
        "reason": "Question passed guardrail checks."
    }


# Run quick test only when this file is executed directly
if __name__ == "__main__":
    # Test guardrail validation
    print(validate_question("Show top 5 employees by PickRate"))

    # Test blocked question
    print(validate_question("Show me employee bank account details"))
