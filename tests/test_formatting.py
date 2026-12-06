from tg_agent.formatting import md_to_html, split_message


def test_md_to_html():
    assert md_to_html("**bold** and *it* <x>") == "<b>bold</b> and <i>it</i> &lt;x&gt;"
    assert md_to_html("# Title") == "<b>Title</b>"
    assert md_to_html("see [site](https://a.b/c?d=1&e=2)") == 'see <a href="https://a.b/c?d=1&amp;e=2">site</a>'
    assert md_to_html("```py\nif a < b: **x**\n```") == "<pre>if a &lt; b: **x**</pre>"
    assert md_to_html("run `a*b*c`") == "run <code>a*b*c</code>"
    assert md_to_html("2 * 3 * 4") == "2 * 3 * 4"


def test_split_message():
    text = "\n".join(["x" * 50] * 200)
    chunks = split_message(text, limit=1000)
    assert all(len(c) <= 1000 for c in chunks)
    assert "".join(chunks).replace("\n", "") == text.replace("\n", "")
    assert split_message("short") == ["short"]
    assert split_message("y" * 2500, limit=1000) == ["y" * 1000, "y" * 1000, "y" * 500]
