"""The identifier rule, which is the whole of the pack's naming policy.

Only two of these inputs can reach the pack through the DSL, but the rule is
written for a raw string rather than for a tag: `Dialect.name` applies it inside
the routine text, the document applies it to every `Name` attribute, and
`Target.identifier` is where `negotiate` reads it — so it is a function of a
string, and it is tested as one.
"""

from p2plc.targets.l5x.capabilities import IDENTIFIER_LIMIT, identifier

LONG_A = "a_very_long_tag_name_that_exceeds_forty_characters_one"
LONG_B = "a_very_long_tag_name_that_exceeds_forty_characters_two"


def test_a_legal_name_is_left_alone() -> None:
    assert identifier("run_motor") == "run_motor"
    assert identifier("Motor1") == "Motor1"
    assert identifier("E_Stop_Healthy") == "E_Stop_Healthy"


def test_identifier_is_idempotent() -> None:
    """Load-bearing, not tidy.

    The document spells one name twice — as an attribute and again inside the
    routine text — and both spellings come through this function. A rule that
    changed its mind on a second pass would let the two sides of one file
    disagree about a tag that both of them believe they agree on.
    """
    for raw in ("1st_scan", "sealed*", "flow-a", "a b", "", "x" * 60, "for", "FOR"):
        once = identifier(raw)
        assert identifier(once) == once, raw


def test_identifier_is_deterministic() -> None:
    """The same name, twice, in one process and out of order — `negotiate` sorts
    names before reporting them, so a rule that varied with call order would put
    a different message in the file on a different machine."""
    for raw in (LONG_A, LONG_B, "sealed*"):
        assert identifier(raw) == identifier(raw)


def test_characters_logix_does_not_accept_become_underscores() -> None:
    assert identifier("sealed*") == "sealed_"
    assert identifier("flow-a") == "flow_a"
    assert identifier("a b") == "a_b"


def test_a_leading_digit_gains_a_prefix_rather_than_losing_the_digit() -> None:
    """`1st_scan` must not become `st_scan`: the digit is the name's, not noise."""
    assert identifier("1st_scan") == "_1st_scan"


def test_a_long_name_is_truncated_to_the_limit() -> None:
    assert len(LONG_A) > IDENTIFIER_LIMIT
    assert identifier(LONG_A) == LONG_A[:IDENTIFIER_LIMIT]


def test_two_long_names_can_truncate_to_one_identifier() -> None:
    """This is the reachable collision, and it is why `E-CAP-003` has to exist.

    Measured: a 51-character tag name compiles today — the frontend refuses a
    name that is not a legal IEC identifier, and length is not part of that rule
    — so two tags sharing a 40-character prefix are a program a user can write,
    and a document that cannot hold both.
    """
    assert LONG_A[:IDENTIFIER_LIMIT] == LONG_B[:IDENTIFIER_LIMIT]
    assert identifier(LONG_A) == identifier(LONG_B)
    assert LONG_A != LONG_B


def test_two_spellings_of_a_reserved_word_stay_two_names() -> None:
    """`for` and `FOR` are different Python names and must stay different tags."""
    assert identifier("for") != identifier("FOR")


def test_an_empty_name_does_not_produce_an_empty_identifier() -> None:
    assert identifier("") == "_"
