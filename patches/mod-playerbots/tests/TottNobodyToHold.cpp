// Patch 0122 (R10): the trigger and the action that send phase 2's tank back to Neptulon ask the same thing: whether the
// list of who fights the party is empty. Both come from the applied module; the list, the way back and the walk are
// game boundaries.
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

namespace
{
void check(bool pass, char const* what)
{
    if (pass)
        return;
    std::cerr << "tott nobody to hold regression: " << what << "\n";
    throw std::runtime_error(what);
}
}  // namespace

struct Player {};
struct Event {};
struct Position
{
    int spot = 0;
};

// Who fights the party: the value of that name, and no other.
using GuidVector = std::vector<int>;
GuidVector attackers;
GuidVector const others = {1, 2};
GuidVector const& Named(std::string const& name) { return name == "attackers" ? attackers : others; }
#define AI_VALUE_REF(type, name) Named(name)

// The way back, only for a tank with nobody to hold.
bool TottBackToNeptulon(Player*, bool nobodyToHold, Position& to)
{
    to.spot = 7;
    return nobodyToHold;
}

struct TottNeptulonTrigger
{
    Player* bot = nullptr;
    bool IsActive();
};
struct TottBackToNeptulonAction
{
    Player* bot = nullptr;
    int walkedTo = 0;
    bool MovePathed(Position const& to)
    {
        walkedTo = to.spot;
        return true;
    }
    bool Execute(Event event);
};

#include "TottNeptulonTrigger.inc"
#include "TottBackToNeptulonExecute.inc"

int main()
{
    TottNeptulonTrigger trigger;
    TottBackToNeptulonAction action;
    check(trigger.IsActive(), "R10: with an empty list the tank is sent back");
    check(action.Execute({}) && action.walkedTo == 7, "R10: and it walks to the spot it was given");
    attackers = {1};
    action.walkedTo = 0;
    check(!trigger.IsActive(), "R10: with somebody on the list it isn't");
    check(!action.Execute({}) && action.walkedTo == 0, "R10: nor does it walk");

    std::cout << "tott nobody to hold: ok\n";
    return 0;
}
