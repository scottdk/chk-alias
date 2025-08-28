from datetime import datetime
def print_bold_color(msg, color_code='32'):
    now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    print(f"\033[1;{color_code}m[{now}] {msg}\033[0m")


import os
import re
import pandas as pd


print_bold_color('=== BEGINNING chk-alias.py RUN ===', '34')

home_dir = os.path.expanduser("~")
alias_pattern = re.compile(r'((?:^[ \t]*#.*\n)*)^[ \t]*alias\s+(\w+)=[\'"](.*)[\'"]', re.MULTILINE)
func_start_pattern = re.compile(r'((?:^[ \t]*#.*\n)*)^(?:function\s+)?(\w+)\s*\(\)\s*\{', re.MULTILINE)

results = []

for root, dirs, files in os.walk(home_dir):
    for fname in files:
        if fname in [".bashrc", ".bash_aliases"]:
            path = os.path.join(root, fname)
            rel_path = "~" + path[len(home_dir):] if path.startswith(home_dir) else path
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
                # Extract aliases with preceding comments
                for match in alias_pattern.finditer(content):
                    comments = match.group(1) or ''
                    name = match.group(2)
                    definition = match.group(3)
                    results.append({
                        "file": rel_path,
                        "type": "alias",
                        "name": name,
                        "definition": definition,
                        "comments": comments.rstrip('\n')
                    })
                # Extract functions with preceding comments
                for func_match in func_start_pattern.finditer(content):
                    comments = func_match.group(1) or ''
                    func_name = func_match.group(2)
                    start = func_match.start()
                    # Find the full function body (brace matching)
                    brace_count = 0
                    in_func = False
                    func_body = []
                    for i, line in enumerate(content[start:].splitlines()):
                        if '{' in line:
                            brace_count += line.count('{')
                            in_func = True
                        if '}' in line and in_func:
                            brace_count -= line.count('}')
                        func_body.append(line)
                        if in_func and brace_count == 0:
                            break
                    results.append({
                        "file": rel_path,
                        "type": "function",
                        "name": func_name,
                        "definition": '\n'.join(func_body),
                        "comments": comments.rstrip('\n')
                    })

df = pd.DataFrame(results)
df = df.sort_values(by="name")

# Merge aliases with the same definition

# Merge all rows (aliases and functions) with the same normalized definition and type
def strip_comments(defn):
    # Remove all lines that are comments
    return '\n'.join([l for l in str(defn).splitlines() if not l.strip().startswith('#')])
def normalize_def(s):
    return ''.join(strip_comments(s).split())

if not df.empty:
    df['definition_norm'] = df['definition'].apply(normalize_def)
    grouped = df.groupby('definition_norm', dropna=False)
    df = grouped.agg({
        'name': lambda x: ', '.join(sorted(set(x))),
        'file': lambda x: ', '.join(sorted(set(x))),
        'type': 'first',
        'definition': 'first',
        'comments': 'first'
    })
    df['count'] = grouped.size().values
    df = df.reset_index(drop=True)
    # Move 'count' after 'type'
    cols = list(df.columns)
    if 'count' in cols and 'type' in cols:
        type_idx = cols.index('type')
        count_idx = cols.index('count')
        if count_idx != type_idx + 1:
            cols.insert(type_idx + 1, cols.pop(count_idx))
        df = df[cols]
    df = df.sort_values(by="name")


# Keep the original 'file' column, and also pivot on the values in it
all_files = set()
for filestr in df['file']:
    all_files.update([f.strip() for f in str(filestr).split(',') if f.strip()])
all_files = sorted(all_files)

for filecol in all_files:
    df[filecol] = df['file'].apply(lambda files: '1' if filecol in [f.strip() for f in str(files).split(',')] else '')

# Move 'file' column to the end
cols = [col for col in df.columns if col != 'file'] + ['file']
df = df[cols]



# Instance logic: for each name, number all occurrences regardless of definition
if 'name' in df.columns:
    # Build a list of (definition, name, type, count, file) tuples
    expanded_rows = []
    for _, row in df.iterrows():
        names = [n.strip() for n in str(row['name']).split(',') if n.strip()]
        for name in names:
            new_row = row.copy()
            new_row['name'] = name
            expanded_rows.append(new_row)
    df = pd.DataFrame(expanded_rows)
    # For each name, assign instance numbers across all rows
    df['instance'] = None
    name_counts = df['name'].value_counts().to_dict()
    name_seen = {name: 0 for name in name_counts}
    for idx, row in df.iterrows():
        name = row['name']
        name_seen[name] += 1
        total = name_counts[name]
        df.at[idx, 'instance'] = f"{name_seen[name]} of {total}"
    # Place 'instance' before 'name'
    cols = list(df.columns)
    if 'instance' in cols and 'name' in cols:
        name_idx = cols.index('name')
        instance_idx = cols.index('instance')
        if instance_idx != name_idx - 1:
            cols.insert(name_idx, cols.pop(instance_idx))
        df = df[cols]

df['definition'] = df['definition'].astype(str).replace({'\r\n|\r|\n': r'\\n'}, regex=True)
df.to_csv("aliases_and_functions.csv", index=False)
df.to_csv("aliases_and_functions.tsv", sep='\t', index=False)

# --- Write rebuilt .bash_aliases file ---
checked_files = [col for col in df.columns if col.startswith('~')]
from collections import defaultdict
block_map = defaultdict(list)
block_keys = []
for _, row in df.iterrows():
    found_in = tuple(sorted([f for f in checked_files if str(row[f]) == '1']))
    missing_from = tuple(sorted([f for f in checked_files if str(row[f]) != '1']))
    found_parents = set(os.path.dirname(f) for f in found_in)
    filtered_missing = [f for f in missing_from if os.path.dirname(f) not in found_parents]
    missing_parents = tuple(sorted(set(os.path.dirname(f) for f in filtered_missing)))
    block_key = (found_in, missing_parents)
    if block_key not in block_keys:
        block_keys.append(block_key)
    block_map[block_key].append(row)

# Step 2: For each block, if any item is a DUPLICATE 1 of N, move all items with the same name from other blocks into this block
name_to_blocks = defaultdict(list)
for block_key, items in block_map.items():
    for item in items:
        name_to_blocks[(item['name'], item['type'])].append((block_key, item))

# Find all names that are duplicates (appear in more than one block)
for (name, typ), block_items in name_to_blocks.items():
    if len(block_items) > 1:
        # Find the block with DUPLICATE 1 of N
        target_block = None
        for block_key, item in block_items:
            if str(item.get('instance', '1 of 1')).startswith('1 of'):
                target_block = block_key
                break
        if target_block:
            # Move all items for this name/type into the target block
            def item_key(r):
                return (r['name'], r['type'], r['definition'])
            existing_keys = set(item_key(i) for i in block_map[target_block])
            for block_key, item in block_items:
                ikey = item_key(item)
                if ikey not in existing_keys:
                    block_map[target_block].append(item)
                    existing_keys.add(ikey)
                if block_key != target_block:
                    block_map[block_key] = [i for i in block_map[block_key] if item_key(i) != ikey]

# Step 3: Write output
with open('.bash_aliases', 'w', encoding='utf-8') as fout:
# breakpoint()
    fout.write('# This file is generated by chk-alias.py\n')
    fout.write('# Contains all unique alias and function definitions found in checked files.\n\n')
    for block_key in block_keys:
        found_in, missing_parents = block_key
        items = block_map[block_key]
        if not items:
            continue
        fout.write('\n')
        if found_in:
            fout.write("\n####################################\n")
            fout.write("# FOUND IN:\n")
            for f in found_in:
                fout.write(f"#     {f}\n")
        if missing_parents and found_in:
            fout.write("# MISSING FROM PARENT FOLDERS:\n")
            for p in missing_parents:
                fout.write(f"#     {p}\n")
        fout.write("####################################\n\n")
        # Group by name/type for duplicate output
        from itertools import groupby
        def namekey(r):
            return (r['name'], r['type'])
        items_sorted = sorted(items, key=namekey)
        for _, group in groupby(items_sorted, key=namekey):
            group_list = list(group)
            if len(group_list) > 1:
                fout.write(f"\n# {group_list[0]['instance'].split(' of ')[1]} DUPLICATES\n")
                for item in group_list:
                    if item.get('comments'):
                        fout.write(item['comments'] + '\n')
                    if item['type'] == 'alias':
                        fout.write(f"alias {item['name']}='{item['definition'].replace('\\n', '\n')}' # LOCATIONS: {item['file']}\n")
                    elif item['type'] == 'function':
                        fout.write(f"{item['definition'].replace('\\n', '\n')} # LOCATIONS: {item['file']}\n")
                fout.write("# =================\n\n")
            else:
                item = group_list[0]
                
                has_comments = item.get('comments')
                if has_comments:
                    # if not last_item_had_comments:
                    #     fout.write('\n')    
                    fout.write('\n' + item['comments'] + '\n')
                if item['type'] == 'alias':
                    fout.write(f"alias {item['name']}='{item['definition'].replace('\\n', '\n')}'\n")
                elif item['type'] == 'function':
                    fout.write(f"{item['definition'].replace('\\n', '\n')}\n")
                
                if has_comments:
                    fout.write('\n')
                # last_item_had_comments = has_comments
                # has_comments = None

print_bold_color('=== BEGINNING chk-alias.py RUN ===', '32')