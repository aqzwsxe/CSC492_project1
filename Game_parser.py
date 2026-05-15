import re
class LudemeNode:
    def __init__(self, name, params=None):
        self.name = name # For example, hop, slide, marker
        self.children = [] # List of child nodes

    def __repr__(self, level=0):
        # This helps us to visualize the tree in the console
        ret = "\t" * level + str(self.name) + "\n"
        for child in self.children:
            ret += child.__repr__(level + 1)
        return ret

"""The Lexer or Tokenizer is the bridge between text file and structured data model
Since Ludii's syntax is Lisp like, this method must be able to distinguish
1: ( )
2: < >
3: Literals: Words like game or piece, and quoted strings like "Tic-Tac-Toe"
"""

def tokenize(text):
    """
    We want to handle 4 main things
    1: Quoted strings
    2: Parentheses
    3: Option brackets
    4: Words/Numbers
    """
    token_pattern = r'\(|\)|<|>|"[^"]*"|[^\s()<>]+'
    tokens = re.findall(token_pattern, text)
    return tokens


def count_ludeme(node, target_names):
    """
    target_names: can be a single string or a list of strings
    Example: count_ludeme(node, ["board", "AlquerqueBoard", "Rectangle"])
    """
    count = 0
    if isinstance(target_names, str):
        target_names = [target_names.lower()]
    else:
        target_names = [t.lower() for t in target_names]

    clean_node_name = node.name.strip('"').lower()

    if clean_node_name in target_names:
        count += 1

    for child in node.children:
        count += count_ludeme(child, target_names)

    return count

# Example Usage for F3 (Complexity):
# captures = count_ludeme(ast_root, "HopCapture")
# print(f"Complexity Score (Captures): {captures}")

def build_ast(tokens, symbol_table):
    if not tokens:
        return None

    token = tokens.pop(0)

    # 1. Handle Structural Opening (Parentheses or Braces)
    if token in ('(', '{'):
        # If it's a brace, the "name" is the brace itself
        # If it's a parenthesis, the next token is the ludeme name
        is_brace = (token == '{')
        node_name = "{" if is_brace else tokens.pop(0)

        # Resolve variables (same as before)
        clean_name = node_name.strip('"')
        if not is_brace and clean_name in symbol_table:
            inner_tokens = tokenize(symbol_table[clean_name])
            return build_ast(inner_tokens, symbol_table)

        root = LudemeNode(node_name)

        # The loop condition: wait for the matching closer
        closer = '}' if is_brace else ')'

        while tokens and tokens[0] != closer:
            child = build_ast(tokens, symbol_table)
            if child:
                root.children.append(child)

        if tokens:
            tokens.pop(0)  # Pop the '}' or ')'
        return root

    # 2. Handle Leaf Nodes (Variables or Literals)
    else:
        clean_token = token.strip('"')
        if clean_token in symbol_table:
            inner_tokens = tokenize(symbol_table[clean_token])
            return build_ast(inner_tokens, symbol_table)
        return LudemeNode(token)


def inject_options(raw_text):
    # Find the first item's board and rules
    # This finds the content between  < > inside the first item
    item_parts = re.findall(r'<([^>]+)>', raw_text)

    if len(item_parts) >= 2:
        board_logic = item_parts[0]  # The first <...> is the board
        rules_logic = item_parts[1]  # The second <...> is the rules

        # Find the game block
        game_match = re.search(r'\(game.*?\n\)', raw_text, re.DOTALL)
        if game_match:
            game_code = game_match.group(0)
            # Replace placeholders
            game_code = game_code.replace("<Model:board>", board_logic)
            game_code = game_code.replace("<Model:rules>", rules_logic)
            return game_code

    return raw_text

# It is used to create the definitions dictionary
def preprocess_definitions(raw_text):
    symbol_table = {}

    # 1. Find all (define "Name" ...) patterns
    # Looks for the word "define", a quoted name and the logic block
    pattern = r'\(define\s+"([^"]+)"\s+(.+?)\)(?=\s*\(define|\s*\(game|\s*$)'
    # Use finditer to get all matches across the file
    matches = re.findall(pattern, raw_text, re.DOTALL)
    for match in matches:
        name = match[0]
        logic = match[1]

        # Store in the dictionary
        # We strip extra whitespace to keep the logic clean
        symbol_table[name] = logic.strip()
    return symbol_table


import re


def resolve_default_option(raw_text):
    # 1. Clean comments
    clean_text = re.sub(r'//.*', '', raw_text)
    substitutions = {}

    # 2. Find all option blocks and collect substitutions
    pos = 0
    while pos < len(clean_text):
        match = re.search(r'\(option\b', clean_text[pos:])
        if not match: break

        start_idx = pos + match.start()
        counter, end_idx = 0, -1
        for i in range(start_idx, len(clean_text)):
            if clean_text[i] == '(':
                counter += 1
            elif clean_text[i] == ')':
                counter -= 1
                if counter == 0:
                    end_idx = i + 1
                    break
        if end_idx == -1: break

        option_block = clean_text[start_idx:end_idx]
        pos = end_idx

        header = re.search(r'\(option\s+".*?"\s+(<.*?>)\s+args:\{(.*?)\}', option_block, re.DOTALL)
        if header:
            placeholder_root = header.group(1).strip("<> ")
            labels = re.findall(r'<(.*?)>', header.group(2))

            # Find the default item marked with *
            item_match = re.search(r'\(item\s+".*?"\s+(.*?)\s+".*?"\s*\)\*', option_block, re.DOTALL)
            if item_match:
                raw_content = item_match.group(1).strip()
                actual_values = re.findall(r'<(.*?)>', raw_content, re.DOTALL)
                if not actual_values:
                    actual_values = [raw_content]

                for i in range(len(labels)):
                    if i < len(actual_values):
                        label = labels[i].strip()
                        val = actual_values[i].strip()

                        # RECURSIVE STRIP: Peels layers like <( ( logic ) )>
                        changed = True
                        while changed:
                            original = val
                            if val.startswith('<') and val.endswith('>'): val = val[1:-1].strip()
                            if val.startswith('(') and val.endswith(')'): val = val[1:-1].strip()
                            changed = (original != val)

                        tag_key = f"<{placeholder_root}:{label}>"
                        substitutions[tag_key] = val

    # 3. ISOLATE the game block before applying substitutions
    game_match = re.search(r'\(\s*game\b', clean_text)
    if not game_match:
        return ""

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

    # If isolation fails, fallback to entire text, otherwise use the game block
    target_logic = clean_text[game_start:game_end] if game_end != -1 else clean_text[game_start:]

    # 4. Apply substitutions to the isolated game logic
    for tag, replacement in substitutions.items():
        parts = tag.strip("<>").split(":")
        if len(parts) == 2:
            root_name = re.escape(parts[0].strip())
            label_name = re.escape(parts[1].strip())
            # Flexible regex for < Root : Label >
            tag_regex = rf"<\s*{root_name}\s*:\s*{label_name}\s*>"
            target_logic = re.sub(tag_regex, replacement, target_logic)

    return target_logic


def parse_ludeme(tokens, symbol_table):
    # Token is the smallest meaningful unit of the code
    # Token are the individual words and punctuation marks.
    # The computer cannot understand a raw string of text, so we break it down into these units first
    token = tokens.pop(0)
    if token == '(':
        name = tokens.pop(0)
        children = []
        while tokens[0] != ')':
            children.append(parse_ludeme(tokens, symbol_table))
        tokens.pop(0)

        if name in symbol_table:
            return symbol_table[name](children)[name]

        return LudemeNode(name, children)
    else:
        return LudemeNode(token)



if __name__ == '__main__':
    # 1. Get the raw text (the full file content)
    full_text = """
    (game "Bagh Guti" 
    (players 2) 
    (equipment { 
        <Board:type>
        (piece "Goat" P1 "StepToEmpty")
        (piece "Tiger" P2 <Tiger:move>)
    }) 
    
    (rules 
        (start { 
            (place Stack "Goat1" (sites {"B2" "D2" "B4" "D4"}) counts:{5 5 5 5})
            (place "Tiger2" <Start:tigerSites>)
        })
        
        (play <Tiger:playMove>)
        
        (end ("NoMovesP2NoPiecesP1"))
    )
)

//------------------------------------------------------------------------------

(option "Start Rules" <Start> args:{ <tigerSites> }
    {
    (item "Opposite" <(sites {"C1" "C5"})> "Initially, the tigers are placed at opposite sites of the top and the bottom of the board.")* 
    (item "Center and Top" <(sites {"C3" "C5"})> "Initially, the tigers are placed at the center and at the middle of the top of the board.") 
})

(option "Board" <Board> args:{ <type> }
    {
    (item "With Diamond" 
        <(board 
            (makeFaces
                (remove 
                    (square 5 diagonals:Alternating)
                    edges:{
                    { {0 0} {1 1} }
                    { {1 1} {2 2} }
                    { {2 2} {3 3} }
                    { {3 3} {4 4} }
                    { {4 0} {3 1} }
                    { {3 1} {2 2} }
                    { {2 2} {1 3} }
                    { {1 3} {0 4} }
                    }
                )
            ) 
            use:Vertex
        )> 
        "Played on a board with the diagonals forming a diamond."
    )* 
    (item "Alquerque" <("AlquerqueBoard" 5 5)> "Played on a Alquerque board.") 
    (item "No diagonal" <(board (square 5) use:Vertex)> "Played on a board with no diagonal.") 
})

(option "Play Rules" <Tiger> args:{ <move> <playMove>}
    {
    (item "Multiple hops" 
        <
        (or
            ("StepToEmpty")
            ("HopSequenceCapture")
        )
        > 
        <
        (if ("SameTurn")
            (or
                (move Pass)
                ("HopSequenceCaptureAgain")
            )
            (forEach Piece top:True)
        )
        >
        "The tiger can jump a sequence of pieces to capture."
    )*
    
    (item "No Multiple hops" 
        <
        (or
            ("StepToEmpty")
            ("HopCapture")
        )
        > 
        <(forEach Piece top:True)>
        "The tiger can not jump a sequence of pieces to capture."
    ) 
    }
)
"""
    raw_ludii_code = full_text

    # 1. Pre-process
    symbols = preprocess_definitions(raw_ludii_code)

    # 2. Resolve Options (Crucial for Bagh Guti)
    merged_game_logic = resolve_default_option(raw_ludii_code)
    print(f"DEBUG: Merged Logic Length: {len(merged_game_logic)}")  # Should be > 0
    if len(merged_game_logic) < 50:
        print(f"DEBUG: Merged Logic Snippet: '{merged_game_logic}'")  # Catch the '()' here

    # --- STEP 3: TOKENIZE ---
    tokens = tokenize(merged_game_logic)
    print(f"DEBUG: Token Count: {len(tokens)}")  # Should be > 100 for a real game

    # 4. Build Tree
    ast_root = build_ast(tokens, symbols)

    # --- STEP 4: DEFENSIVE VISUAL VERIFICATION ---
    # We check if children exist before accessing index 0 to avoid IndexError
    if ast_root and hasattr(ast_root, 'children') and len(ast_root.children) > 0:
        # In a Ludii game block, the first child is usually the game name string
        game_name_node = ast_root.children[0]
        game_name = game_name_node.name.strip('"')

        print(f"--- AST for {game_name} ---")
        print(ast_root)
        print("-" * 40)

        # --- STEP 5: FEATURE EXTRACTION ---
        print("--- Statistical Feature Extraction ---")

        # 1. Isolate the equipment node to avoid counting rule keywords as pieces
        equipment_node = next((child for child in ast_root.children if child.name.lower() == "equipment"), ast_root)

        # List of ludemes that define a board structure
        board_ludemes = ["board", "AlquerqueBoard", "Square", "Hex", "Rectangle", "Triangular"]

        features = {
            "GameName": game_name,
            "PieceDiversity": count_ludeme(equipment_node, "piece"),
            "CaptureMechanics": count_ludeme(ast_root, ["HopCapture", "HopSequenceCapture"]),
            "DecisionComplexity": count_ludeme(ast_root, ["if", "or", "forEach", "phase"]), # Added phase
            "WinningConditions": count_ludeme(ast_root, ["result", "end"]),
            "BoardDefinition": count_ludeme(ast_root, board_ludemes) # Use the list here
        }

        for feature, value in features.items():
            print(f"{feature}: {value}")
    else:
        print("CRITICAL: AST was not built correctly. Root has no children.")