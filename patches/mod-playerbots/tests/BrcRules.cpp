// Patch 0092: the pure rules of Blackrock Caverns' bot strategy, compiled from the applied module's BRCRules.h.
#include <cmath>
#include <cstdint>
#include <iostream>
#include <stdexcept>
#include <utility>
#include <vector>

#include "BRCRules.h"

namespace
{
void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "brc rules regression: " << what << "\n";
    throw std::runtime_error(what);
}

bool same(float a, float b) { return std::fabs(a - b) < 0.01f; }

using namespace BrcRules;
using Posts = std::vector<std::pair<std::uint64_t, std::uint64_t>>;
}  // namespace

int main()
{
    // Corla: a beam holder leaves at 70 stacks of Evolution and goes back only once the aura is gone.
    check(LeaveBeam(70), "leaves the beam at 70 stacks");
    check(!LeaveBeam(69), "keeps the beam at 69 stacks");
    check(EnterBeam(0), "takes the beam with no stacks");
    check(!EnterBeam(1) && !EnterBeam(69) && !EnterBeam(70), "takes the beam at 0 stacks only");

    // Out of the beams, it stays where it stepped until the aura is gone: its stacks never fall while it lasts, and
    // stock movement could walk it back through a beam.
    check(WaitOutEvolution(70, true, true), "a holder that stepped aside at 70 stacks stays aside");
    check(WaitOutEvolution(85, false, false), "anyone at 70 stacks or more stays out");
    check(WaitOutEvolution(12, true, false), "a holder kept from its post waits there for the aura to go");
    check(!WaitOutEvolution(12, true, true), "a holder near its post goes back on");
    check(!WaitOutEvolution(0, true, false), "a holder with no stacks walks back to its post");
    check(!WaitOutEvolution(69, false, false), "a bot without a post moves freely below 70 stacks");

    // One damage dealer per zealot, ranged first, the same answer whatever order the group comes in.
    Posts const two = BeamPosts({ 20, 10 }, { { 3, false }, { 2, true }, { 1, false } });
    check(two == (Posts{ { 10, 2 }, { 20, 1 } }), "two zealots and three dealers: two posts, ranged first");
    check(BeamPosts({ 10, 20 }, { { 1, false }, { 3, false }, { 2, true } }) == two, "the posts ignore input order");
    check(BeamPosts({ 10, 20 }, { { 7, false } }) == (Posts{ { 10, 7 } }), "two zealots and one dealer: one post");
    check(BeamPosts({}, { { 7, true } }).empty() && BeamPosts({ 10 }, {}).empty(), "nothing to pair, no post");

    // The post: 3 yards in front of the zealot, on the line to its beam's source.
    Point const post = BeamPost({ 0.0f, 0.0f }, { 0.0f, 10.0f });
    check(same(post.x, 0.0f) && same(post.y, 7.0f), "post 3 yards from the zealot toward the source");
    Point const slanted = BeamPost({ 0.0f, 0.0f }, { 6.0f, 8.0f });
    check(same(slanted.x, 4.2f) && same(slanted.y, 5.6f), "a slanted beam: both axes move toward the source");
    Point const close = BeamPost({ 0.0f, 0.0f }, { 1.0f, 1.0f });
    check(same(close.x, 0.0f) && same(close.y, 0.0f), "a source closer than 3 yards is the post");

    // Karsh: the tank takes him into the lava until 5 stacks, and back in when under 5 s are left.
    check(KarshStep(0, 0) == LavaStep::Enter, "enters at 0 stacks");
    check(KarshStep(3, 16000) == LavaStep::Enter, "stays in while heating");
    check(KarshStep(5, 17000) == LavaStep::Hold, "holds at 5 stacks");
    check(KarshStep(5, 4999) == LavaStep::Enter, "enters again at 4,999 ms");
    check(KarshStep(5, 5000) == LavaStep::Hold, "holds at 5,000 ms");
    check(KarshStep(9, 4000) == LavaStep::Enter, "more stacks still need a refresh");

    std::cout << "brc rules: ok\n";
    return 0;
}
