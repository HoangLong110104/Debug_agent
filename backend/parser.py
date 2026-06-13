import re
from bs4 import BeautifulSoup


def is_html(text):
    return "<html" in text.lower()


def parse_html(text):
    return BeautifulSoup(text, "html.parser").get_text("\n")


def extract_error(text):
    result = {
        "file": None,
        "line": None,
        "error_type": None,
        "keywords": []
    }

    m = re.search(r'File "(.+?)", line (\d+)', text)
    if m:
        result["file"] = m.group(1)
        result["line"] = int(m.group(2))

    m = re.search(r'(\w+Error)', text)
    if m:
        result["error_type"] = m.group(1)

    result["keywords"] = re.findall(r'\b\w+\b', text.lower())[:10]

    return result


def normalize_error(input_data):
    if is_html(input_data):
        text = parse_html(input_data)
    else:
        text = input_data

    return extract_error(text), text