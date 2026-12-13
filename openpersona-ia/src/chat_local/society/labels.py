from chat_local.i18n import tr


LABELS = {
    "observer": "Observador", "mayor": "Prefeito", "sandbox": "Modo livre",
    "economy": "Econômico", "balanced": "Equilibrado", "advanced": "Avançado",
    "easy": "Fácil", "normal": "Normal", "hard": "Difícil",
    "house": "Casa", "farm": "Fazenda", "market": "Mercado", "hospital": "Hospital",
    "school": "Escola", "hall": "Prefeitura", "park": "Parque", "library": "Biblioteca",
    "factory": "Fábrica", "lab": "Centro de pesquisa",
    "farmer": "Agricultor", "merchant": "Comerciante", "doctor": "Médico", "teacher": "Professor",
    "builder": "Construtor", "worker": "Trabalhador", "researcher": "Pesquisador",
    "administrator": "Administrador", "": "Desempregado",
    "curious": "Curioso", "cooperative": "Cooperativo", "practical": "Prático", "quiet": "Reservado",
    "learn": "Aprender", "save": "Economizar", "community": "Ajudar a comunidade", "care": "Cuidar da saúde",
    "agriculture": "Agricultura", "energy": "Energia", "medicine": "Medicina", "education": "Educação",
    "industry": "Produção industrial", "lower_tax": "Reduzir impostos", "raise_tax": "Aumentar impostos",
    "food": "Alimentos", "goods": "Produtos", "treasury": "Tesouro municipal",
    "idle": "Disponível", "rest": "Descansar", "eat": "Comer", "work": "Trabalhar", "buy": "Comprar alimento",
    "buy_goods": "Comprar produto", "use_goods": "Consumir produto", "sell": "Vender", "talk": "Conversar",
    "help": "Ajudar", "study": "Estudar", "visit": "Visitar", "heal": "Buscar atendimento",
    "job": "Procurar emprego", "open": "Abrir um mercado", "propose": "Apresentar proposta",
    "vote_yes": "Votar a favor", "vote_no": "Votar contra",
    "needs": "Atender às necessidades", "stock": "Repor estoque", "vote": "Participar da votação",
    "shortage": "Escassez de alimentos", "growth": "Crescimento econômico", "unemployment": "Desemprego",
    "festival": "Festival", "discovery": "Descoberta científica", "infrastructure": "Problema de infraestrutura",
    "donation": "Doação", "arrival": "Chegada de moradores", "migration": "Migração",
    "storm": "Tempestade", "outage": "Falta de energia",
    "population": "População", "happiness": "Felicidade", "health": "Saúde",
    "employment": "Emprego", "cash": "Dinheiro em circulação", "price": "Preço dos alimentos",
    "technology": "Tecnologia", "food_production": "Produção de alimentos",
    "goods_price": "Preço dos produtos",
}
STAT_LABELS = {key: value for key, value in LABELS.items() if key in (
    "population", "happiness", "health", "education", "employment", "cash", "treasury", "price", "goods_price", "technology",
)}
STAT_LABELS["food"] = LABELS["food_production"]


def label(code):
    return tr(LABELS.get(code, code))


def event_text(code, *args):
    templates = {
        "founded": "Cidade fundada · {0}", "built": "Construção concluída · {0}",
        "arrival": "Novo morador · {0}", "migration": "{0} mudou de cidade.",
        "election": "Eleição municipal · {0} assume o mandato.",
        "proposal": "Proposta apresentada · {0}", "passed": "Proposta aprovada · {0}",
        "rejected": "Proposta rejeitada · {0}", "technology": "Melhoria pesquisada · {0}",
        "dialogue": "{0} e {1} conversaram sobre {2}.",
        "conversation": "{0} · {1}",
        "hired": "Novo emprego · {0}", "decision": "Decisão da IA · {0} · {1}",
        "bought": "Comprou · {0}", "sold": "Vendeu · {0}",
        "helped": "Ajudou {0}.", "spoke": "Conversou com {0}.",
        "completed": "Atividade concluída · {0}",
    }
    if code not in templates:
        return label(code)
    if code == "decision":
        args = tuple(label(arg) for arg in args)
    elif code in ("built", "proposal", "passed", "rejected", "technology", "hired", "bought", "sold", "completed"):
        args = (label(args[0]),) if args else ()
    elif code == "dialogue" and len(args) == 3:
        args = (*args[:2], label(args[2]))
    try:
        return tr(templates[code]).format(*args)
    except (IndexError, ValueError):
        return label(code)
