from sphinx.domains.cpp import DefinitionParser


class Config:
    cpp_id_attributes = []
    cpp_paren_attributes = []


def test_plain_initializer():
    parser = DefinitionParser('int n = 42', location=None, config=Config())
    declaration = parser.parse_declaration('member', 'member')
    parser.assert_end()
    assert str(declaration) == 'int n = 42'
