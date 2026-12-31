// Standalone GSUB reference for this project's ASCII test lines.
// Run offline on trusted project fonts. No HarfBuzz, compiler, or manifest.
// Input: one document per line. Output: space-separated glyph IDs per line.
#include <algorithm>
#include <cstdint>
#include <fstream>
#include <iostream>
#include <iterator>
#include <stdexcept>
#include <string>
#include <vector>

using std::vector;
using Glyph = uint16_t;
using Offset = size_t;

class Reference {
    struct Rule {
        int kind;
        Offset pos;
    };
    vector<unsigned char> data;
    vector<vector<Rule>> rules;
    vector<int> roots;
    vector<Glyph> tape;
    Offset cmap;
    bool trace;
    static constexpr int depth_limit = 16;

    int word(Offset p) const {
        return (data.at(p) << 8) + data.at(p + 1);
    }
    Offset wide(Offset p) const {
        return (Offset(word(p)) << 16) + word(p + 2);
    }
    bool tag(Offset p, const char *s) const {
        return p + 4 <= data.size() && std::equal(s, s + 4, data.begin() + p);
    }
    Offset table(const char *name) const {
        for (int i = 0; i < word(4); ++i) {
            Offset p = 12 + i * 16;
            if (tag(p, name)) return wide(p + 8);
        }
        throw std::runtime_error(name);
    }
    Glyph glyph(int ch) const {
        int n = word(cmap + 6) / 2;
        for (int i = 0; i < n; ++i) {
            Offset end = cmap + 14 + 2 * i;
            if (ch > word(end)) continue;
            Offset start = end + 2 + 2 * n;
            int index = ch - word(start);
            if (index < 0) return 0;
            int delta = word(start + 2 * n);
            Offset pos = start + 4 * n;
            if (!word(pos)) return Glyph(ch + delta);
            int id = word(pos + word(pos) + index * 2);
            return id ? Glyph(id + delta) : 0;
        }
        return 0;
    }
    // Coverage 2 and ClassDef 2 use the same binary search, with
    // different meanings for the last word of the selected interval.
    int ranges(Offset p, int g, bool classes) const {
        int lo = 0, hi = word(p + 2);
        while (lo < hi) {
            int mid = (lo + hi) / 2;
            Offset a = p + 4 + 6 * mid;
            if (g < word(a)) hi = mid;
            else if (g > word(a + 2)) lo = mid + 1;
            else return word(a + 4) + (classes ? 0 : g - word(a));
        }
        return classes ? 0 : -1;
    }
    int coverage(Offset p, int g) const {
        if (word(p) == 2) return ranges(p, g, false);
        int lo = 0, hi = word(p + 2);
        while (lo < hi) {
            int mid = (lo + hi) / 2;
            int id = word(p + 4 + 2 * mid);
            if (g < id) hi = mid;
            else if (g > id) lo = mid + 1;
            else return mid;
        }
        return -1;
    }
    int class_of(Offset p, int g) const {
        if (word(p) == 2) return ranges(p, g, true);
        int i = g - word(p + 2);
        return i < 0 || i >= word(p + 4) ? 0 : word(p + 6 + 2 * i);
    }
    bool match(Offset p, Offset at, int n, int pos, int step) const {
        if (n && (pos < 0 || pos >= size() || pos + step * (n - 1) < 0 ||
                  pos + step * (n - 1) >= size())) return false;
        for (int i = 0; i < n; ++i, pos += step)
            if (coverage(p + word(at + 2 * i), tape[pos]) < 0) return false;
        return true;
    }
    int size() const { return static_cast<int>(tape.size()); }

    // A substitution can insert or delete glyphs. Since the project has
    // no intervening ignored marks, the current match stays contiguous.
    int records(Offset q, int n, int start, int width, int depth) {
        for (int i = 0; i < n; ++i, q += 4) {
            int slot = word(q);
            if (slot >= width || start + slot >= size()) continue;
            int before = size();
            apply(word(q + 2), start + slot, depth + 1);
            // The next record can reuse this slot, even if the previous
            // record removed the last glyph of the matched sequence.
            width = std::max(slot + 1, width + size() - before);
        }
        return width;
    }
    int subtable(Rule rule, int pos, int depth) {
        Offset p = rule.pos;
        int k = rule.kind, fmt = word(p), g = tape[pos];
        if (k == 5 && fmt == 3) {
            int n = word(p + 2);
            if (!match(p, p + 6, n, pos, 1)) return -1;
            return records(p + 6 + 2 * n, word(p + 4), pos, n, depth);
        }
        if (k == 6 || k == 8) {
            int index = 0;
            if (k == 8) {
                index = coverage(p + word(p + 2), g);
                if (index < 0) return -1;
            }
            Offset q = p + (k == 8 ? 4 : 2);
            int back = word(q);
            if (!match(p, q + 2, back, pos - 1, -1)) return -1;
            q += 2 + 2 * back;
            int n = 1;
            if (k == 6) {
                n = word(q);
                if (!match(p, q + 2, n, pos, 1)) return -1;
                q += 2 + 2 * n;
            }
            int next = word(q);
            if (!match(p, q + 2, next, pos + n, 1)) return -1;
            q += 2 + 2 * next;
            if (k == 6) return records(q + 2, word(q), pos, n, depth);
            tape[pos] = word(q + 2 + 2 * index);
            return 1;
        }
        int index = coverage(p + word(p + 2), g);
        if (index < 0) return -1;
        if (k == 1) {
            tape[pos] = fmt == 1 ? Glyph(g + word(p + 4)) : word(p + 6 + 2 * index);
            return 1;
        }
        if (k == 2) {
            Offset row = p + word(p + 6 + 2 * index);
            int n = word(row);
            if (!n) tape.erase(tape.begin() + pos);
            else if (n > 1) tape.insert(tape.begin() + pos, n - 1, 0);
            for (int j = 0; j < n; ++j) tape[pos + j] = word(row + 2 + 2 * j);
            return n;
        }
        if (k != 4 && k != 5) throw std::runtime_error("Unsupported lookup");
        Offset classes = 0;
        if (k == 5 && fmt == 2) {
            classes = p + word(p + 4);
            index = class_of(classes, g);
        }
        Offset sets = p + (classes ? 6 : 4);
        if (index >= word(sets)) return -1;
        int step = word(sets + 2 + 2 * index);
        if (!step) return -1;
        Offset group = p + step;
        for (int i = 0; i < word(group); ++i) {
            Offset row = group + word(group + 2 + 2 * i);
            int n = word(row + (k == 4 ? 2 : 0));
            if (pos + n > size()) continue;
            int j = 1;
            for (; j < n; ++j) {
                int id = tape[pos + j];
                if (classes) id = class_of(classes, id);
                if (id != word(row + 2 + 2 * j)) break;
            }
            if (j != n) continue;
            if (k == 5) return records(row + 2 + 2 * n, word(row + 2), pos, n, depth);
            tape[pos] = word(row);
            tape.erase(tape.begin() + pos + 1, tape.begin() + pos + n);
            return 1;
        }
        return -1;
    }

    // -1 means no match; zero means a deletion at the current cursor.
    int apply(int id, int pos, int depth) {
        if (depth > depth_limit) return -1;
        if (trace && depth) {
            std::clog << id << ' ' << pos;
            for (int g : tape) std::clog << ' ' << g;
            std::clog << '\n';
        }
        for (Rule rule : rules.at(id)) {
            int consumed = subtable(rule, pos, depth);
            if (consumed >= 0) return consumed;
        }
        return -1;
    }

public:
    Reference(std::istream &file, bool trace)
        : data(std::istreambuf_iterator<char>(file), {}), trace(trace) {
        Offset c = table("cmap");
        cmap = c + wide(c + 8);
        if (word(cmap) != 4) throw std::runtime_error("Expected cmap format 4");
        Offset base = table("GSUB");
        if (wide(base) != 0x10000) throw std::runtime_error("Expected GSUB 1.0");
        Offset scripts = base + word(base + 4);
        Offset features = base + word(base + 6);
        Offset directory = base + word(base + 8);
        if (word(scripts) != 1 || !tag(scripts + 2, "DFLT"))
            throw std::runtime_error("Expected a single default script");
        Offset script = scripts + word(scripts + 6);
        Offset lang = script + word(script);
        // FontComputer has one required feature and no optional features.
        if (word(lang + 4) || word(lang + 2) >= word(features))
            throw std::runtime_error("Unexpected language system");
        Offset feature = features + word(features + 6 + 6 * word(lang + 2));
        for (int j = 0; j < word(feature + 2); ++j)
            roots.push_back(word(feature + 4 + 2 * j));
        std::sort(roots.begin(), roots.end());
        rules.resize(word(directory));
        for (int i = 0; i < int(rules.size()); ++i) {
            Offset h = directory + word(directory + 2 + 2 * i);
            // The only nonzero flags are RightToLeft (irrelevant to GSUB)
            // and IgnoreBaseGlyphs on the inactive directory fillers.
            if (word(h + 2) > 2) throw std::runtime_error("Unsupported lookup flags");
            for (int j = 0; j < word(h + 4); ++j) {
                int k = word(h);
                Offset p = h + word(h + 6 + 2 * j);
                if (k == 7) {
                    if (word(p) != 1) throw std::runtime_error("Expected extension format 1");
                    k = word(p + 2);
                    p += wide(p + 4);
                }
                int f = word(p);
                bool known = (k == 1 && (f == 1 || f == 2)) ||
                             ((k == 2 || k == 4 || k == 8) && f == 1) ||
                             (k == 5 && f >= 1 && f <= 3) || (k == 6 && f == 3);
                if (!known) throw std::runtime_error("Unexpected subtable format");
                rules[i].push_back({k, p});
            }
        }
    }
    void run(const std::string &line) {
        tape.clear();
        for (unsigned char ch : line) {
            if (ch < 32 || ch > 126) throw std::runtime_error("Expected printable ASCII");
            tape.push_back(glyph(ch));
        }
        for (int id : roots) {
            if (rules.at(id).at(0).kind == 8) {
                for (int pos = size() - 1; pos >= 0; --pos) apply(id, pos, 0);
            } else {
                for (int pos = 0; pos < size();) {
                    int consumed = apply(id, pos, 0);
                    pos += consumed < 0 ? 1 : consumed;
                }
            }
        }
        for (int i = 0; i < size(); ++i) std::cout << (i ? " " : "") << tape[i];
        std::cout << '\n';
    }
};

int main(int argc, char **argv) {
    std::ios::sync_with_stdio(false);
    if (argc < 2 || argc > 3 || (argc == 3 && std::string(argv[2]) != "--trace")) {
        std::cerr << "Usage: reference FontComputer.ttf [--trace]\n";
        return 1;
    }
    try {
        std::ifstream file(argv[1], std::ios::binary);
        if (!file) throw std::runtime_error("Cannot open input font");
        Reference model(file, argc == 3);
        std::string line;
        while (std::getline(std::cin, line)) model.run(line);
    } catch (const std::exception &error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
