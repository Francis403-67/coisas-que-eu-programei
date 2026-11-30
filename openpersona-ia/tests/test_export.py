from chat_local.export import format_chat_export


def test_markdown_export_includes_messages_and_image_names():
    stored_image_path = "/tmp/0123456789abcdef0123456789abcdef_foto.png"
    output = format_chat_export(
        "Meu chat",
        [
            {
                "role": "user",
                "content": "O que aparece aqui?",
                "image_paths": f'["{stored_image_path}"]',
            },
            {"role": "assistant", "content": "Uma paisagem.", "image_paths": "[]"},
        ],
    )

    assert "# Meu chat" in output
    assert "## Você" in output
    assert "Imagem anexada: foto.png" in output
    assert "Uma paisagem." in output


def test_plain_text_export_has_no_markdown_headings():
    output = format_chat_export(
        "Meu chat",
        [{"role": "assistant", "content": "Resposta", "image_paths": "[]"}],
        markdown=False,
    )

    assert output.startswith("Meu chat\n")
    assert "IA:\nResposta" in output
    assert "## " not in output
