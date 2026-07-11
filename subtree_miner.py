import csv
import os
import re
from collections import Counter


class SimpleNode:
    def __init__(self, name):
        self.name = name
        self.children = []


def parse_txt_to_tree(file_path):
    with open(file_path, 'r', encoding='utf-8') as f:
        lines = f.readlines()

    if not lines:
        return None

    root = None
    stack = []

    for line in lines:
        stripped = line.rstrip('\r\n')
        if not stripped.strip():
            continue

        if '\t' in stripped:
            depth = len(stripped) - len(stripped.lstrip('\t'))
        else:
            leading_spaces = len(stripped) - len(stripped.lstrip(' '))
            depth = leading_spaces // 4

        node_name = stripped.strip()

        if node_name in ('(', ')', '{', '}'):
            continue

        new_node = SimpleNode(node_name)

        if depth == 0:
            root = new_node
            stack = [(new_node, 0)]
        else:
            while stack and stack[-1][1] >= depth:
                stack.pop()

            if stack:
                parent_node = stack[-1][0]
                parent_node.children.append(new_node)

            stack.append((new_node, depth))
    return root


def clean_token_name(name):
    # Strips off common Lisp/Ludii structural formatting symbols and lowercases
    clean = name.strip('"').strip("'").strip("(").strip(")").strip("{").strip("}").strip().lower()
    if not clean or clean in ('(', ')', '{', '}'):
        return "value"
    return clean


def sanitize_feature_name(feature_str):
    cleaned = re.sub(r'[\(\)\{\}]', '', feature_str)
    cleaned = re.sub(r'(->\s*)+', '-> ', cleaned)
    if cleaned.endswith("->"): cleaned = cleaned[:-2]
    if cleaned.startswith("->"): cleaned = cleaned[2:]
    return re.sub(r'\s+', ' ', cleaned).strip()


def extract_subtrees(node, mined_features):
    if not node:
        return

    parent_name = clean_token_name(node.name)
    if parent_name in ('', '->', 'value'):
        return

    if parent_name and parent_name != "gamename_literal":
        mined_features.append(parent_name)
        if parent_name.isdigit():
            mined_features.append("num")

    # Type A: Depth-1 subtree (Parent -> Immediate child)
    for child in node.children:
        child_name = clean_token_name(child.name)
        if child_name in ('', '->'):
            continue

        if parent_name == "game" and child_name not in ["players", "equipment", "rules"]:
            child_name = "gamename_literal"

        raw_feature = f"{parent_name} -> {child_name}"
        sanitized = sanitize_feature_name(raw_feature)
        if sanitized and "->" in sanitized:
            mined_features.append(sanitized)

            if child_name.isdigit():
                gen_feature = f"{parent_name} -> num"
                mined_features.append(sanitize_feature_name(gen_feature))

        # Type B: Depth-2 subtree (Parent -> Child -> Grandchild)
        for grandchild in child.children:
            grandchild_name = clean_token_name(grandchild.name)
            if grandchild_name in ('', '->'):
                continue

            raw_grandchild_feature = f"{parent_name} -> {child_name} -> {grandchild_name}"
            sanitized_grandchild = sanitize_feature_name(raw_grandchild_feature)
            if sanitized_grandchild and "->" in sanitized_grandchild:
                mined_features.append(sanitized_grandchild)

                if grandchild_name.isdigit():
                    gen_grandchild = f"{parent_name} -> {child_name} -> num"
                    mined_features.append(sanitize_feature_name(gen_grandchild))

    for child in node.children:
        extract_subtrees(child, mined_features)


# =====================================================================
# UPDATED HORIZONTAL RELATION EXTRACTION (KEYWORD MATCHING & GROUPING)
# =====================================================================
def extract_victory_siblings(root_node, mined_features):
    """
    Traverses the tree to find raw Ludii terminal markers ('end', 'result', or 'win').
    Collects ALL horizontal siblings under that parent, groups them into a single
    cohesive structural feature string, and logs the parent block context.
    """
    if not root_node:
        return

    def traverse(node, parent=None):
        if not node:
            return

        node_name = clean_token_name(node.name)

        # Explicit target matching for your chosen keywords
        if node_name in ['end', 'result', 'win']:
            if parent:
                parent_name = clean_token_name(parent.name)

                if parent_name not in ('', '->', 'value'):
                    mined_features.append(f"victory_parent::{parent_name}")

                # 1. Collect all valid sibling names under this parent container
                sibling_names = []
                for sibling in parent.children:
                    sibling_name = clean_token_name(sibling.name)
                    if sibling_name in ('', '->', 'value'):
                        continue
                    sibling_names.append(sibling_name)

                # 2. Group them horizontally into a single structured feature string
                if sibling_names:
                    # Sorting ensures that the same set of siblings always produces the exact same feature column
                    sorted_siblings = sorted(list(set(sibling_names)))
                    grouped_siblings_str = " -> ".join(sorted_siblings)

                    # Log the complete horizontal context block
                    mined_features.append(f"victory_siblings_group::{grouped_siblings_str}")

                    # Log the parent-to-group combination correctly
                    if parent_name not in ('', '->', 'value'):
                        pair_feat = f"victory_block_layout::{parent_name}::({grouped_siblings_str})"

                        # Correct assignment order
                        sanitized_layout = sanitize_feature_name(pair_feat)
                        mined_features.append(sanitized_layout)
                        print(sanitized_layout)

        for child in node.children:
            traverse(child, node)

    traverse(root_node, None)

def mine_all_games(input_folder, min_frequency=2):
    global_feature_counter = Counter()
    game_features_map = {}

    print(f"Scanning generated AST text files inside: {input_folder}...")

    for root_dir, dirs, files in os.walk(input_folder):
        for file_name in files:
            if file_name.endswith(".txt"):
                file_path = os.path.join(root_dir, file_name)

                relative_path = os.path.relpath(file_path, input_folder)
                game_unique_key = os.path.splitext(relative_path)[0]
                game_unique_key = game_unique_key.replace('\\', '/')

                tree_root = parse_txt_to_tree(file_path)

                local_features = []
                # Mine original subtrees
                extract_subtrees(tree_root, local_features)
                # Mine updated parent/sibling structural rules
                extract_victory_siblings(tree_root, local_features)
                print(local_features)
                unique_local_features = {f for f in local_features if f and f != "->"}

                for feat in unique_local_features:
                    global_feature_counter[feat] += 1

                game_features_map[game_unique_key] = unique_local_features

    valid_dictionary = [feat for feat, count in global_feature_counter.items()
                        if count >= min_frequency and len(feat.strip()) > 0]

    print(f"\nMining complete!")
    print(f"Total unique clean structures/nodes discovered: {len(global_feature_counter)}")
    print(f"Features kept after threshold filtering (freq >= {min_frequency}): {len(valid_dictionary)}")

    return sorted(valid_dictionary), game_features_map


def generate_ml_matrix(valid_dictionary, game_features_map, output_csv_path):
    headers = ["GamePath"] + valid_dictionary

    with open(output_csv_path, 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(headers)

        for game_path, active_features in game_features_map.items():
            row = [game_path]

            for feature in valid_dictionary:
                if feature in active_features:
                    row.append(1)
                else:
                    row.append(0)

            writer.writerow(row)

    print(f"[SUCCESS] Machine learning training matrix compiled at: {output_csv_path}")


def generate_ml_matrix_with_targets(valid_dictionary, game_features_map, output_csv_path):
    headers = ["GamePath", "target_class"] + valid_dictionary

    print(f"\nCompiling dynamic self-contained matrix with explicit leaf class targets...")
    with open(output_csv_path, 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(headers)

        for game_path, active_features in game_features_map.items():
            path_parts = game_path.split('/')
            target_class = "/".join(path_parts[:-1]) if len(path_parts) > 1 else path_parts[0]

            row = [game_path, target_class]
            for feature in valid_dictionary:
                row.append(1 if feature in active_features else 0)

            writer.writerow(row)

    print(f"[SUCCESS] Unified self-contained matrix exported to: {output_csv_path}")


if __name__ == "__main__":
    AST_TEXT_FOLDER = "parsed_asts"
    OUTPUT_MATRIX = "my_version_mined_features_matrix.csv"
    UPDATED_MATRIX = "my_version_mined_features_matrix_with_targets.csv"

    if not os.path.exists(AST_TEXT_FOLDER):
        print(f"Error: Folder '{AST_TEXT_FOLDER}' not found. Please run your parser first.")
    else:
        feature_vocabulary, game_maps = mine_all_games(AST_TEXT_FOLDER, min_frequency=2)

        generate_ml_matrix(feature_vocabulary, game_maps, OUTPUT_MATRIX)
        generate_ml_matrix_with_targets(feature_vocabulary, game_maps, UPDATED_MATRIX)