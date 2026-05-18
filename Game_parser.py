import re


class LudemeNode:
    def __init__(self, name, params=None):
        self.name = name
        self.children = []

    def __repr__(self, level=0):
        ret = "\t" * level + str(self.name) + "\n"
        for child in self.children:
            ret += child.__repr__(level + 1)
        return ret


def tokenize(text):
    clean_text = re.sub(r'//.*', '', text)
    token_pattern = r'\(|\)|<|>|\{|\}|"[^"]*"|[^\s()<>{}]+'
    return re.findall(token_pattern, clean_text)


def count_ludeme(node, target_names):
    count = 0
    if isinstance(target_names, str):
        target_names = [target_names.lower()]
    else:
        target_names = [t.lower() for t in target_names]

    # Handle split syntax nodes like 'Slide:to' gracefully
    clean_node_name = node.name.strip('"').lower()

    for target in target_names:
        if target in clean_node_name:
            count += 1
            break

    for child in node.children:
        count += count_ludeme(child, target_names)
    return count


def build_ast(tokens, symbol_table):
    if not tokens:
        return None

    token = tokens.pop(0)

    if token in ('(', '{'):
        is_brace = (token == '{')
        if not tokens: return None
        node_name = "{" if is_brace else tokens.pop(0)

        if node_name in (')', '}'):
            return None

        clean_name = node_name.strip('"')
        if not is_brace and clean_name in symbol_table:
            inner_tokens = tokenize(symbol_table[clean_name])
            return build_ast(inner_tokens, symbol_table)

        root = LudemeNode(node_name)
        closer = '}' if is_brace else ')'

        while tokens and tokens[0] != closer:
            if tokens[0] in (')', '}'):
                tokens.pop(0)
                continue
            child = build_ast(tokens, symbol_table)
            if child:
                root.children.append(child)

        if tokens:
            tokens.pop(0)
        return root
    else:
        if token in (')', '}', '<', '>'):
            return None
        clean_token = token.strip('"')
        if clean_token in symbol_table:
            inner_tokens = tokenize(symbol_table[clean_token])
            return build_ast(inner_tokens, symbol_table)
        return LudemeNode(token)


def preprocess_definitions(raw_text):
    symbol_table = {}
    pattern = r'\(define\s+"([^"]+)"\s+(.+?)\)(?=\s*\(define|\s*\(game|\s*$)'
    matches = re.findall(pattern, raw_text, re.DOTALL)
    for match in matches:
        symbol_table[match[0]] = match[1].strip()
    return symbol_table


def parse_and_compile_game(raw_text):
    clean_text = re.sub(r'//.*', '', raw_text)

    game_match = re.search(r'\(\s*game\b', clean_text)
    if not game_match: return None

    game_start = game_match.start()
    counter = 0
    game_end = -1
    for i in range(game_start, len(clean_text)):
        if clean_text[i] == '(':
            counter += 1
        elif clean_text[i] == ')':
            counter -= 1
            if counter == 0:
                game_end = i + 1
                break

    game_block_text = clean_text[game_start:game_end] if game_end != -1 else clean_text[game_start:]

    options = {}
    pos = 0
    while pos < len(clean_text):
        opt_match = re.search(r'\(option\b', clean_text[pos:])
        if not opt_match: break

        o_start = pos + opt_match.start()
        c, o_end = 0, -1
        for i in range(o_start, len(clean_text)):
            if clean_text[i] == '(':
                c += 1
            elif clean_text[i] == ')':
                c -= 1
                if c == 0:
                    o_end = i + 1
                    break
        if o_end == -1: break

        block = clean_text[o_start:o_end]
        pos = o_end

        header = re.search(r'\(option\s+".*?"\s+<(.*?)>\s+args:\{(.*?)\}', block, re.DOTALL)
        if header:
            opt_root = header.group(1).strip()
            labels = re.findall(r'<(.*?)>', header.group(2))

            item_match = re.search(r'\(item\s+"[^"]+"\s+(.*)', block, re.DOTALL)
            if item_match:
                item_interior = item_match.group(1).strip()

                content_blocks = []
                depth = 0
                current_block = []

                for char in item_interior:
                    if char == '<':
                        if depth > 0: current_block.append(char)
                        depth += 1
                    elif char == '>':
                        depth -= 1
                        if depth > 0:
                            current_block.append(char)
                        else:
                            content_blocks.append("".join(current_block).strip())
                            current_block = []
                    else:
                        if depth > 0: current_block.append(char)

                    if depth == 0 and len(content_blocks) >= len(labels):
                        break

                if not content_blocks:
                    content_blocks = [item_interior]

                for idx, label in enumerate(labels):
                    if idx < len(content_blocks):
                        options[f"{opt_root}:{label.strip()}"] = content_blocks[idx].strip()
                        if len(labels) == 1:
                            options[opt_root] = content_blocks[idx].strip()

    raw_tokens = tokenize(game_block_text)
    compiled_tokens = []

    i = 0
    while i < len(raw_tokens):
        if raw_tokens[i] == '<' and (i + 2) < len(raw_tokens) and raw_tokens[i + 2] == '>':
            lookup_key = raw_tokens[i + 1].strip()
            normalized_key = "".join(lookup_key.split())
            normalized_options = {"".join(k.split()): v for k, v in options.items()}

            if normalized_key in normalized_options:
                replacement_text = normalized_options[normalized_key]
                replacement_tokens = tokenize(replacement_text)
                compiled_tokens.extend(replacement_tokens)
            else:
                compiled_tokens.extend(raw_tokens[i:i + 3])
            i += 3
        else:
            compiled_tokens.append(raw_tokens[i])
            i += 1

    return compiled_tokens


if __name__ == '__main__':
    # Initialized using your structural Surakarta string block layout
    full_text = """
    (define "NumPiecesBetweenDiagonalStep"
    (count Sites 
        in:(forEach 
            (intersection 
                (sites Incident Cell of:Cell at:(if (!= (between) Off) (between) (from))) 
                (sites Incident Cell of:Cell at:(to))
            )
            if:(is Occupied (site))
        )
    )
)

(define "ToEmptyAndBlocked"
    (and 
        (is Empty (to))
        (= 2 ("NumPiecesBetweenDiagonalStep"))
    )
)

(define "NotBlockedOrNotMaxSlide"
    (or
        (= (between) (to)) 
        (!= 2 ("NumPiecesBetweenDiagonalStep"))
    )
)

(define "ToEmptyAndNotBlocked"
    (and 
        (is Empty (to))
        (!= 2 ("NumPiecesBetweenDiagonalStep"))
    )
)

(define "QueenMove"
    (or
        (move Slide)
        (move Slide Diagonal
            (between if:(is Empty (between)))
            (to 
                if:("ToEmptyAndBlocked")
                (apply if:("NotBlockedOrNotMaxSlide"))
            )
        )
        #1
    )
)

//------------------------------------------------------------------------------

(game "Hex Amazons" 
    (players 2) 
    (equipment { 
        (board (hex 7)) 
        (piece "Queen" Each ("QueenMove" (then (moveAgain))))
        (piece "Dot" Neutral)
    }) 
    (rules 
        (start { 
            (place "Queen1" {"B2" "G2" "E5" "B7"})
            (place "Queen2" {"L12" "G12" "L7" "I9"})
        })
        
        phases:{
        (phase "Opening" P1
            (play (forEach Piece "QueenMove"))
            (nextPhase Mover "Playing")
        )
        (phase "Playing" 
            (play 
                (if ("SameTurn")
                    (or
                        (move Shoot (piece "Dot0"))
                        (move Shoot (piece "Dot0") Diagonal
                            (between if:(is Empty (between)))
                            (to if:("ToEmptyAndNotBlocked"))
                        )
                    )
                    (forEach Piece)
                )
            )
        )
        }
        
        (end ("BlockWin")) 
    )
)
"""
    symbols = preprocess_definitions(full_text)
    final_tokens = parse_and_compile_game(full_text)
    ast_root = build_ast(final_tokens, symbols)

    if ast_root and hasattr(ast_root, 'children') and len(ast_root.children) > 0:
        game_name = ast_root.children[0].name.strip('"')
        print(f"--- AST for {game_name} ---")
        print(ast_root)
        print("-" * 40)
        print("--- Statistical Feature Extraction ---")

        equipment_node = next((child for child in ast_root.children if child.name.lower() == "equipment"), ast_root)

        # Complete board variants profile library
        board_ludemes = ["board", "surakartaboard", "alquerqueboard", "square", "hex", "rectangle", "triangular",
                         "wedge"]

        features = {
            "GameName": game_name,
            "PieceDiversity": count_ludeme(equipment_node, "piece"),
            # Multi-pattern capture dictionary catching substring patterns dynamically
            "CaptureMechanics": count_ludeme(ast_root, ["hopcapture", "hopsequencecapture", "custodialcapture",
                                                        "intervenecapture", "custodial", "surround", "remove",
                                                        "slide:to", "capture", "captureall"]),
            "DecisionComplexity": count_ludeme(ast_root, ["if", "or", "and", "foreach", "phase", "nextphase", ">="]),
            "WinningConditions": count_ludeme(ast_root, ["result", "end", "piecetypereachwin", "byscore"]),
            "BoardDefinition": count_ludeme(ast_root, board_ludemes)
        }

        for feature, value in features.items():
            print(f"{feature}: {value}")