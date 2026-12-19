"""The declared people, as other code reads them (spec: people, "An identity maps to the person
whose emails hold it", "A person's shape doesn't say what kind of actor holds a role";
people-config design D1, D3)."""

from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from troupe.core.identity import Identity, Kind
from troupe.core.people import (
    Person,
    declared,
    holders,
    holders_said,
    holds,
    is_email,
    person_for,
)

ADA = {"emails": ["ada@example.com", "ada@personal.dev"], "roles": ["director", "qa"]}
SAM = {"emails": ["sam@example.com"], "roles": ["qa"]}
LEE = {"roles": ["ops"]}
CONFIG = {"people": {"sam": SAM, "ada": ADA, "lee": LEE}}


def test_with_no_people_in_config_nobody_is_declared_and_nobody_holds_director() -> None:
    assert declared({}) == {}
    assert holders({}, "director") == ()
    assert person_for({}, "ada@example.com") is None


def test_each_person_is_declared_with_their_emails_and_roles_in_handle_order() -> None:
    assert list(declared(CONFIG).items()) == [
        ("ada", Person("ada", ("ada@example.com", "ada@personal.dev"), ("director", "qa"))),
        ("lee", Person("lee", (), ("ops",))),
        ("sam", Person("sam", ("sam@example.com",), ("qa",))),
    ]


@pytest.mark.parametrize(
    "identity", ["ada@example.com", "Ada@Example.COM", "ADA@PERSONAL.DEV", "ada@personal.dev"]
)
def test_an_email_a_person_lists_maps_to_them_in_any_case(identity: str) -> None:
    assert person_for(CONFIG, identity) == "ada"


def test_an_identity_nobody_lists_maps_to_no_person() -> None:
    assert person_for(CONFIG, "bob@example.com") is None


@pytest.mark.parametrize("identity", ["ada", "sam", "lee", "Ada"])
def test_an_identity_equal_to_a_handle_maps_to_no_person(identity: str) -> None:
    assert person_for(CONFIG, identity) is None


def test_a_bare_name_listed_by_mistake_never_maps_to_a_person() -> None:
    # config refuses it, but a config tree with one in it must still never match an OS login
    assert person_for({"people": {"ada": {"emails": ["ada"]}}}, "ada") is None


def test_a_roles_holders_are_the_people_naming_it_in_handle_order() -> None:
    assert holders(CONFIG, "qa") == ("ada", "sam")
    assert holders(CONFIG, "director") == ("ada",)
    assert holders(CONFIG, "ops") == ("lee",)
    assert holders(CONFIG, "auditor") == ()


@pytest.mark.parametrize(
    "people",
    [
        "not a group",
        ["ada"],
        {"ada": "not a group"},
        {"ada": ["ada@example.com"]},
        {"Ada_L": {"emails": ["ada@example.com"]}},
        {"ada": {"emails": "ada@example.com"}},
        {"ada": {"emails": [7, None, {"a": 1}], "roles": "qa"}},
    ],
)
def test_a_malformed_tree_is_read_without_raising_leaving_out_what_isnt_a_person(
    people: Any,  # noqa: ANN401
) -> None:
    config = {"people": people}
    assert all(person.emails == () and person.roles == () for person in declared(config).values())
    assert person_for(config, "ada@example.com") is None
    assert holders(config, "qa") == ()


@pytest.mark.parametrize(
    "value",
    [
        "ada@example.com",
        "123+sam@users.noreply.github.com",
        "ada@localhost",
        "a@b",
        "first.last+tag@sub.example.co.uk",
    ],
)
def test_an_email_is_one_at_with_something_either_side_and_no_space(value: str) -> None:
    assert is_email(value)


@pytest.mark.parametrize(
    "value",
    [
        "ada",
        "bob",
        "",
        "@",
        "ada@",
        "@example.com",
        "a@b@c",
        "ada @example.com",
        "ada@ex ample",
        "ada@example.com\n",
        "\tada@example.com",
    ],
)
def test_a_bare_name_or_anything_else_without_one_at_between_two_parts_isnt_an_email(
    value: str,
) -> None:
    assert not is_email(value)


_PART = st.text(
    alphabet=st.characters(blacklist_categories=("Zs", "Zl", "Zp", "Cc"), blacklist_characters="@"),
    min_size=1,
    max_size=12,
)


@given(local=_PART, domain=_PART, upper=st.booleans())
def test_person_for_finds_every_listed_email_in_either_case(
    local: str, domain: str, upper: bool
) -> None:
    email = f"{local}@{domain}"
    config = {"people": {"ada": {"emails": [email]}}}
    asked = email.upper() if upper else email.lower()
    expected = "ada" if asked.casefold() == email.casefold() and is_email(asked) else None
    assert person_for(config, asked) == expected


@pytest.mark.parametrize("kind", ["human", "agent"])
def test_the_lookup_takes_the_identitys_value_so_its_the_same_whatever_kind_of_actor(
    kind: Kind,
) -> None:
    identity = Identity(kind, "ada@example.com", "override")
    assert person_for(CONFIG, identity.id) == "ada"


# Whether an identity holds a role (spec: people, "An identity holds a role when its person holds
# it"; status-holders design D1).


def test_a_holders_identity_in_another_case_holds_their_role_and_not_director() -> None:
    assert holds(CONFIG, "Sam@Example.com", "qa")
    assert not holds(CONFIG, "Sam@Example.com", "director")


def test_an_identity_nobody_lists_holds_no_role_director_included() -> None:
    assert not holds(CONFIG, "bob@example.com", "director")
    assert not holds(CONFIG, "bob@example.com", "qa")


def test_with_no_people_every_identity_holds_director_and_nothing_else() -> None:
    config = {"roles": {"qa": {"description": "Checks behaviour"}}}
    for identity in ["ada@example.com", "ada", "bot"]:
        assert holds(config, identity, "director")
        assert not holds(config, identity, "qa")


def test_with_no_identity_resolved_director_is_held_only_when_no_people_are_configured() -> None:
    assert holds({}, None, "director")
    assert not holds({}, None, "qa")
    assert not holds(CONFIG, None, "director")
    assert not holds(CONFIG, None, "qa")


def test_a_handle_given_as_the_identity_holds_nothing() -> None:
    assert not holds(CONFIG, "sam", "qa")


@pytest.mark.parametrize("kind", ["human", "agent"])
def test_holding_looks_only_at_the_identitys_value_never_its_kind(kind: Kind) -> None:
    identity = Identity(kind, "sam@example.com", "override")
    assert holds(CONFIG, identity.id, "qa")


@given(
    st.sampled_from(["ada@example.com", "SAM@example.com", "bob@example.com", "lee", "x@y.z"]),
    st.sampled_from(["director", "qa", "ops", "auditor"]),
)
def test_with_people_holding_is_exactly_the_persons_being_among_the_holders(
    identity: str, role: str
) -> None:
    handle = person_for(CONFIG, identity)
    assert holds(CONFIG, identity, role) == (handle is not None and handle in holders(CONFIG, role))


# How every message says who holds a role (owner's example on #148, question 9)


@pytest.mark.parametrize(
    ("handles", "you", "said"),
    [
        (("sam",), None, "held by sam"),
        (("ada", "sam"), None, "held by ada, sam"),
        (("ada", "lee", "sam"), "lee", "held by you, ada, sam"),
        (("sam",), "sam", "held by you"),
        (("ada", "sam"), "bob", "held by ada, sam"),
        ((), None, "nobody holds qa"),
        ((), "sam", "nobody holds qa"),
    ],
)
def test_holders_are_said_with_commas_you_first_when_you_hold_it(
    handles: tuple[str, ...], you: str | None, said: str
) -> None:
    assert holders_said("qa", handles, you=you) == said
