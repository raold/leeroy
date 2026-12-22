// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.

#include "TestHarness.h"

#include <cctype>
#include <cstddef>
#include <deque>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <map>
#include <regex>
#include <set>
#include <sstream>
#include <string>
#include <vector>

namespace
{
// Every source file under src, by path, without its line comments.
std::map<std::filesystem::path, std::string> Sources()
{
    std::map<std::filesystem::path, std::string> files;
    std::regex const comment(R"re(//.*)re");
    for (auto const& entry : std::filesystem::recursive_directory_iterator(LEEROY_SOURCE))
    {
        std::string const ext = entry.path().extension().string();
        if (!entry.is_regular_file() || (ext != ".cpp" && ext != ".h"))
            continue;

        std::ifstream in(entry.path(), std::ios::binary);
        std::istringstream lines(std::string(std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>()));
        std::string code;
        for (std::string line; std::getline(lines, line);)
            code += std::regex_replace(line, comment, "") + "\n";
        files[entry.path().lexically_normal()] = code;
    }

    return files;
}

// Where `#include "name"` in `from` leads: beside `from` first, then any source file of that name; empty when the
// file is not one of ours (a core header).
std::filesystem::path Included(std::map<std::filesystem::path, std::string> const& files,
    std::filesystem::path const& from, std::string const& name)
{
    std::filesystem::path const beside = (from.parent_path() / name).lexically_normal();
    if (files.count(beside))
        return beside;

    std::string const leaf = std::filesystem::path(name).filename().string();
    for (auto const& entry : files)
        if (entry.first.filename().string() == leaf)
            return entry.first;

    return {};
}

// The string `name` holds as `name = "..."` or `#define name "..."`, looked for in `file`, then in the files it
// includes with quotes, nearest first; false when none of them defines it.
bool Resolve(std::map<std::filesystem::path, std::string> const& files, std::filesystem::path const& file,
    std::string const& name, std::string& value)
{
    std::regex const define("(?:\\b" + name + "\\s*=\\s*|#define\\s+" + name + "\\s+)\"([^\"]*)\"");
    std::regex const include(R"re(#include\s+"([^"]+)")re");
    std::deque<std::filesystem::path> queue{ file };
    std::set<std::filesystem::path> seen{ file };
    while (!queue.empty())
    {
        std::filesystem::path const current = queue.front();
        queue.pop_front();
        std::string const& code = files.at(current);
        std::smatch match;
        if (std::regex_search(code, match, define))
        {
            value = match[1].str();
            return true;
        }

        for (std::sregex_iterator it(code.begin(), code.end(), include), end; it != end; ++it)
        {
            std::filesystem::path const next = Included(files, current, (*it)[1].str());
            if (!next.empty() && seen.insert(next).second)
                queue.push_back(next);
        }
    }

    return false;
}

// What InstanceScript::SetHeaders keeps of a header: its letters only (InstanceScript.cpp:169-178).
std::string CoreKeeps(std::string const& header)
{
    std::string kept;
    for (char c : header)
        if (std::isalpha(static_cast<unsigned char>(c)))
            kept.push_back(c);
    return kept;
}
}

// Codex P1 on #696: the core keeps only a header's letters, so "TJS2" was stored as "TJS" and let pandaria's
// "T J S ..." save through. Every SetHeaders call in leeroy's sources names a header the core keeps whole.
LEEROY_TEST(DungeonSaves_EveryHeaderSurvivesTheCore)
{
    std::map<std::filesystem::path, std::string> const files = Sources();
    std::regex const call(R"re(\bSetHeaders\(\s*([^)]*?)\s*\))re");
    std::regex const literal(R"re(^"([^"]*)"$)re");
    std::size_t calls = 0;
    for (auto const& [file, code] : files)
    {
        for (std::sregex_iterator it(code.begin(), code.end(), call), end; it != end; ++it)
        {
            ++calls;
            std::string const argument = (*it)[1].str();
            std::string header;
            std::smatch quoted;
            if (std::regex_match(argument, quoted, literal))
                header = quoted[1].str();
            else
                CHECK(Resolve(files, file, argument, header));

            CHECK(!header.empty());
            CHECK_EQ(CoreKeeps(header), header);
        }
    }

    // Blackrock Caverns, Throne of the Tides and the Jade Serpent at least, so the scan cannot pass on finding none.
    CHECK(calls >= 3);
}
