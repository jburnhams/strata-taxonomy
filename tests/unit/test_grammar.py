import pytest
from hypothesis import given
from hypothesis import strategies as st
from sample_checkout import CONCEPTS, FACETS, GLOSSARY, WORDS

from taxonomy import grammar
from taxonomy.grammar import Bullet, Record


def test_a_glossary_is_its_entries_and_the_prose_between_them():
    parts = grammar.parse(GLOSSARY)
    assert [p.key if isinstance(p, Record) else "prose" for p in parts] == ["prose", "steer", "prose", "eval", "prose"]
    steer = parts[1]
    assert isinstance(steer, Record)
    assert steer.label == "steer"
    assert steer.value("Aliases") == "nudge, mid-run message"
    assert steer.value("History") == "2026-11-26 added. A long note that goes on over a second line."
    assert steer.value("Example") is None
    assert "inside a fence" in str(parts[0])
    assert parts[2] == "\n---\n\n## Checking\n\n"
    assert grammar.render(parts) == GLOSSARY


def test_a_field_keeps_a_note_before_its_colon_and_a_nested_list():
    (_, area, tail) = grammar.parse(FACETS)
    assert isinstance(area, Record)
    notes = area.fields[2]
    assert (notes.name, notes.lead) == ("Value notes", " (the one-line descriptions):")
    assert notes.value.split("\n") == ["", "  - `steer`: redirecting", "    a run", "  - `eval`: testing"]
    assert area.fields[3] == Bullet(name="Agreement", value="kappa 0.86 (3 raters): good.")
    assert tail == "\nThis paragraph belongs to no field.\n"
    assert grammar.render([area]) in FACETS


def test_a_heading_without_fields_is_prose():
    for text in ("### x (`x`)", "### x (`x`)\n\nWords.\n", "### x (`x`)\n- **A**: b\n", "", "\n"):
        assert all(isinstance(p, str) for p in grammar.parse(text)), text
        assert grammar.render(grammar.parse(text)) == text


def test_a_file_that_cannot_be_written_back_is_refused():
    with pytest.raises(ValueError, match="does it end with a newline"):
        grammar.parse("### x (`x`)\n\n- **A**: b")


@given(
    st.lists(
        st.sampled_from(["### a (`a`)", "", "- **F**: v", "- **F** (n): v", "  more", "```", "words", "## B", "- x"])
    )
)
def test_any_mix_of_lines_is_written_back_exactly(lines: list[str]):
    text = "".join(f"{x}\n" for x in lines)
    assert grammar.render(grammar.parse(text)) == text


def test_lists_keep_their_columns_line_endings_and_quoting():
    concepts = grammar.parse_csv(CONCEPTS)
    assert (concepts.newline, concepts.columns[:2], len(concepts.rows)) == ("\r\n", ["id", "name"], 3)
    assert concepts.rows[1]["aliases"] == 'bacon "ham"'
    assert grammar.parse_csv(WORDS).newline == "\n"
    assert grammar.render_csv(concepts) == CONCEPTS
    for bad in ('a,b\n"1",2\n', "a,b\n1\n", "a,b\n1,2,3\n", "a,b\n1,2"):
        with pytest.raises(ValueError, match="cannot be written back"):
            grammar.parse_csv(bad)


@pytest.mark.parametrize(
    ("text", "folded"), [("Sub-Agent", "sub agent"), (" `tool_call` ", "tool call"), ("“x”", "“x”")]
)
def test_fold(text: str, folded: str):
    assert grammar.fold(text) == folded
