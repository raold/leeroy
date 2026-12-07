// This file is part of leeroy (mod-leeroy), released under the GNU GPL v2. See LICENSE.
#include "LeeroyOwnerMove.h"
#include "LeeroyProtocol.h"
#include "TestHarness.h"
#include <nlohmann/json.hpp>
#include <algorithm>
#include <cmath>
#include <fstream>
#include <limits>
#include <stdexcept>
#include <string>
#include <vector>

using namespace Leeroy::OwnerMove;
using json = nlohmann::json;

namespace
{
std::vector<json> Rows()
{
    std::ifstream file(LEEROY_TEST_FIXTURES "/owner_move_protocol.jsonl");
    if (!file)
        throw std::runtime_error("cannot open the owner_move fixture");
    std::vector<json> rows;
    for (std::string line; std::getline(file, line);)
        if (!line.empty())
            rows.push_back(json::parse(line));
    return rows;
}

json Row(std::string_view name)
{
    for (auto const& row : Rows())
        if (row.at("name").get<std::string>() == name)
            return row;
    throw std::runtime_error("missing owner_move fixture row");
}

Sample At(std::int64_t t, std::uint32_t f, std::uint32_t target = 0)
{
    Sample s;
    s.t = t;
    s.f = f;
    s.target = target;
    return s;
}

std::vector<std::int64_t> Times(Batch const& batch)
{
    std::vector<std::int64_t> out;
    for (auto const& s : batch.samples)
        out.push_back(s.t);
    return out;
}

std::string Show(std::vector<std::int64_t> const& times)
{
    std::string out;
    for (auto t : times)
        out += std::to_string(t) + " ";
    return out;
}
}

LEEROY_TEST(OwnerMove_HzIsClampedToTwoToTwenty)
{
    CHECK_EQ(ClampHz(10), 10u);
    CHECK_EQ(ClampHz(2), 2u);
    CHECK_EQ(ClampHz(20), 20u);
    CHECK_EQ(ClampHz(1), 2u);
    CHECK_EQ(ClampHz(0), 2u);
    CHECK_EQ(ClampHz(-5), 2u);
    CHECK_EQ(ClampHz(21), 20u);
    CHECK_EQ(ClampHz(std::numeric_limits<std::int64_t>::max()), 20u);
    CHECK_EQ(ClampHz(kDefaultHz), 10u);
}

LEEROY_TEST(OwnerMove_CoreFlagsBecomeTheSampleBits)
{
    CHECK_EQ(MovementBits(0, 0), 0u);
    CHECK_EQ(MovementBits(Core::Forward | Core::StrafeLeft, 0), std::uint32_t(Forward | StrafeLeft));
    CHECK_EQ(MovementBits(Core::Backward | Core::StrafeRight, 0), std::uint32_t(Backward | StrafeRight));
    CHECK_EQ(MovementBits(Core::Left, 0), std::uint32_t(TurnLeft));
    CHECK_EQ(MovementBits(Core::Right, 0), std::uint32_t(TurnRight));
    CHECK_EQ(MovementBits(Core::Falling, 0), std::uint32_t(Falling));
    CHECK_EQ(MovementBits(Core::FallingFar, 0), std::uint32_t(Falling));
    CHECK_EQ(MovementBits(Core::Swimming, 0), std::uint32_t(Swimming));
    CHECK_EQ(MovementBits(Core::Flying, 0), std::uint32_t(Flying));
    CHECK_EQ(MovementBits(Core::Walking, 0), std::uint32_t(Walking));
    // A jump and a mouse turn are packets, not flags.
    CHECK_EQ(MovementBits(Core::Forward, Core::OpJump), std::uint32_t(Forward | Jump));
    CHECK_EQ(MovementBits(0, Core::OpSetFacing), std::uint32_t(Facing));
    // Flags that are not his keys: transport, pitch, can-fly, root, pending stops.
    CHECK_EQ(MovementBits(0x200u | 0x40u | 0x80u | 0x1000000u | 0x800u | 0x4000u, 0x0EEu), 0u);
}

LEEROY_TEST(OwnerMove_UnitsAreCentiYardsAndMilliradians)
{
    CHECK_EQ(Centi(1.234f), 123);
    CHECK_EQ(Centi(-5800.125f), -580013);
    CHECK_EQ(Centi(std::numeric_limits<float>::infinity()), 0);
    CHECK_EQ(Centi(std::nanf("")), 0);
    CHECK_EQ(Centi(1e30f), std::numeric_limits<std::int32_t>::max());
    CHECK_EQ(Centi(-1e30f), std::numeric_limits<std::int32_t>::min());
    CHECK_EQ(Milliradians(0.0f), 0);
    CHECK_EQ(Milliradians(3.14159265f), 3142);
    CHECK_EQ(Milliradians(-0.1f), 6183);
    CHECK_EQ(Milliradians(6.28318548f), 0);
    CHECK_EQ(Milliradians(7.0f), 717);
    CHECK_EQ(Milliradians(std::nanf("")), 0);
    CHECK(Milliradians(6.2831f) <= 6283);
    CHECK_EQ(CentiSpeed(7.0f), 700);
    CHECK_EQ(CentiSpeed(-1.0f), 0);
    CHECK_EQ(CentiSpeed(1e9f), 65535);
    CHECK_EQ(CentiSpeed(std::nanf("")), 0);
}

LEEROY_TEST(OwnerMove_SameKeyPacketsAreCappedAtTheRate)
{
    Sampler s;
    s.Configure(10);
    s.Packet(At(1000, Forward | Packet), 1000);               // first: kept
    s.Packet(At(1030, Forward | Packet | Facing), 1030);      // same keys within 100 ms: held
    s.Packet(At(1060, Forward | Packet), 1060);               // replaces it, the mouse turn stays marked
    s.Tick(std::nullopt, 1080);
    auto none = s.TakeBatch(999);
    CHECK(!none);
    s.Tick(std::nullopt, 1100);                               // the spacing has passed: the held one goes
    auto batch = s.TakeBatch(1100);
    CHECK(batch.has_value());
    if (!batch)
        return;
    CHECK_EQ(Show(Times(*batch)), Show({1000, 1060}));
    CHECK(batch->samples[1].f & Facing);
    CHECK_EQ(batch->seq, 1u);
    CHECK_EQ(batch->dropped, 0u);
}

LEEROY_TEST(OwnerMove_EveryKeyChangeIsKeptAtItsOwnTime)
{
    Sampler s;
    s.Configure(10);
    s.Packet(At(1000, Forward | Packet), 1000);
    s.Packet(At(1020, Forward | Packet | Facing), 1020);      // held
    s.Packet(At(1040, Forward | StrafeLeft | Packet), 1040);  // a key change: the held one first, then this
    s.Packet(At(1050, Forward | Packet), 1050);               // strafe released
    s.Packet(At(1060, Forward | Jump | Packet), 1060);        // a jump is always kept
    s.Packet(At(1070, Forward | Falling | Packet), 1070);     // airborne
    s.Packet(At(1080, Forward | Falling | Packet), 1080);     // same keys within the spacing: held
    auto batch = s.TakeBatch(1080);
    CHECK(batch.has_value());
    if (!batch)
        return;
    CHECK_EQ(Show(Times(*batch)), Show({1000, 1020, 1040, 1050, 1060, 1070}));
    CHECK(batch->samples[1].f & Facing);
    s.Tick(std::nullopt, 1170);
    auto next = s.TakeBatch(2080);
    CHECK(next.has_value());
    if (next)
        CHECK_EQ(Show(Times(*next)), Show({1080}));
}

LEEROY_TEST(OwnerMove_StillIsOneSampleASecond)
{
    Sampler s;
    s.Configure(10);
    for (std::uint64_t now = 1000; now <= 3000; now += 45)
        s.Tick(At(std::int64_t(now), Combat), now);
    auto batch = s.TakeBatch(3100);
    CHECK(batch.has_value());
    if (!batch)
        return;
    CHECK_EQ(Show(Times(*batch)), Show({1000, 2035}));
}

LEEROY_TEST(OwnerMove_AChangedTargetOrCastIsKeptAtTheRate)
{
    Sampler s;
    s.Configure(10);
    s.Tick(At(1000, 0, 0), 1000);         // first read: kept
    s.Tick(At(1050, 0, 77), 1050);        // a new target within 100 ms: waits
    s.Tick(At(1100, 0, 77), 1100);        // kept
    s.Tick(At(1200, 0, 77), 1200);        // nothing changed: not kept
    auto cast = At(1300, 0, 77);
    cast.spell = 42833;
    s.Tick(cast, 1300);                   // a cast began: kept
    auto mounted = At(1400, Mounted, 77);
    s.Tick(mounted, 1400);                // mounted: kept
    auto faster = At(1500, Mounted, 77);
    faster.speed = 1400;
    s.Tick(faster, 1500);                 // a new run speed: kept
    auto moved = At(1600, Mounted, 77);
    moved.speed = 1400;
    moved.x = 500;
    s.Tick(moved, 1600);                  // a read's position alone is not a change (packets carry that)
    auto batch = s.TakeBatch(1600);
    CHECK(batch.has_value());
    if (batch)
        CHECK_EQ(Show(Times(*batch)), Show({1000, 1100, 1300, 1400, 1500}));
}

LEEROY_TEST(OwnerMove_AHeldPacketWinsOverARead)
{
    Sampler s;
    s.Configure(10);
    s.Packet(At(1000, Forward | Packet), 1000);
    s.Packet(At(1040, Forward | Packet), 1040);      // held
    s.Tick(At(1090, Forward, 9), 1090);              // within the spacing: the read is not taken
    s.Tick(At(1100, Forward, 9), 1100);              // the held packet goes, not the read
    s.Tick(At(1150, Forward, 9), 1150);              // the read's new target waits for the spacing
    s.Tick(At(1200, Forward, 9), 1200);
    auto batch = s.TakeBatch(1200);
    CHECK(batch.has_value());
    if (batch)
        CHECK_EQ(Show(Times(*batch)), Show({1000, 1040, 1200}));
}

LEEROY_TEST(OwnerMove_AtMostOneBatchASecond)
{
    Sampler s;
    s.Configure(10);
    CHECK(!s.TakeBatch(500));                         // nothing kept: no event at all
    s.Tick(At(1000, 0), 1000);
    auto first = s.TakeBatch(1000);
    CHECK(first.has_value() && first->seq == 1u);
    s.Packet(At(1100, Forward | Packet), 1100);
    CHECK(!s.TakeBatch(1500));                        // half a second after the last one
    auto second = s.TakeBatch(2000);
    CHECK(second.has_value());
    if (second)
    {
        CHECK_EQ(second->seq, 2u);
        CHECK_EQ(Show(Times(*second)), Show({1100}));
    }
    CHECK(!s.TakeBatch(3000));                        // nothing new: no event
}

LEEROY_TEST(OwnerMove_ABatchKeepsItsCapacityAndCountsTheRest)
{
    Sampler s;
    s.Configure(20);
    for (std::size_t i = 0; i < kMaxBatch + 5; ++i)
        s.Packet(At(std::int64_t(1000 + i), (i % 2 ? Forward : Backward) | Packet), 1000 + i);
    auto batch = s.TakeBatch(1100);
    CHECK(batch.has_value());
    if (!batch)
        return;
    CHECK_EQ(batch->samples.size(), kMaxBatch);
    CHECK_EQ(batch->dropped, 5u);
    CHECK_EQ(batch->samples.front().t, 1000);
    s.Packet(At(1200, Forward | Packet), 1200);
    auto next = s.TakeBatch(2100);
    CHECK(next.has_value() && next->dropped == 0u && next->samples.size() == 1u);
}

LEEROY_TEST(OwnerMove_ResetDropsWhatWasNotSentAndKeepsTheSequence)
{
    Sampler s;
    s.Configure(10);
    s.Tick(At(1000, 0), 1000);
    CHECK(s.TakeBatch(1000).has_value());
    s.Packet(At(1100, Forward | Packet), 1100);
    s.Packet(At(1150, Forward | Packet), 1150);       // held
    s.Reset();
    s.Tick(std::nullopt, 1300);
    CHECK(!s.TakeBatch(2500));
    s.Tick(At(3000, 0), 3000);                         // the first read after a reset is kept
    auto batch = s.TakeBatch(3000);
    CHECK(batch.has_value());
    if (batch)
    {
        CHECK_EQ(batch->seq, 2u);
        CHECK_EQ(Show(Times(*batch)), Show({3000}));
    }
}

LEEROY_TEST(OwnerMove_TheRateSetsTheSpacing)
{
    Sampler s;
    s.Configure(50);
    CHECK_EQ(s.Hz(), 20u);
    s.Packet(At(1000, Forward | Packet), 1000);
    s.Packet(At(1030, Forward | Packet), 1030);
    s.Tick(std::nullopt, 1050);                        // 50 ms at 20 Hz
    auto batch = s.TakeBatch(1050);
    CHECK(batch.has_value());
    if (batch)
        CHECK_EQ(Show(Times(*batch)), Show({1000, 1030}));
    s.Configure(0);
    CHECK_EQ(s.Hz(), 2u);
    s.Packet(At(2000, Forward | Packet), 2000);
    s.Packet(At(2400, Forward | Packet), 2400);        // 400 ms at 2 Hz: held
    s.Tick(std::nullopt, 2450);
    s.Tick(std::nullopt, 2500);
    auto slow = s.TakeBatch(2500);
    CHECK(slow.has_value());
    if (slow)
        CHECK_EQ(Show(Times(*slow)), Show({2000, 2400}));
}

LEEROY_TEST(OwnerMove_TheBatchIsTheSharedFixtureLine)
{
    auto const expected = Row("batch").at("msg");
    Batch batch;
    batch.seq = 3;
    Sample a;
    a.t = 1700000000100;
    a.ct = 5000100;
    a.map = 571;
    a.x = 580012;
    a.y = 62034;
    a.z = 66025;
    a.o = 3142;
    a.f = Forward | Combat | Packet;
    a.speed = 700;
    Sample b = a;
    b.t = 1700000000350;
    b.ct = 5000348;
    b.x = 580188;
    b.z = 66030;
    b.f = Forward | StrafeLeft | Jump | Combat | Packet;
    b.target = 123456;
    b.targetEntry = 36612;
    Sample c = b;
    c.t = 1700000000900;
    c.ct = 0;
    c.o = 3200;
    c.f = Combat;
    c.spell = 42833;
    batch.samples = {a, b, c};
    auto line = EncodeBatch(1700000001000, 1, 10, batch);
    CHECK(line.find('\n') == std::string::npos);
    CHECK(json::parse(line) == expected);
    CHECK(line.size() < Leeroy::kMaxLineBytes);
}

LEEROY_TEST(OwnerMove_AFullBatchFitsOneBridgeLine)
{
    Batch batch;
    batch.seq = std::numeric_limits<std::uint64_t>::max();
    batch.dropped = std::numeric_limits<std::uint32_t>::max();
    Sample worst;
    worst.t = std::numeric_limits<std::int64_t>::max();
    worst.ct = worst.map = worst.f = worst.target = worst.targetEntry = worst.spell =
        std::numeric_limits<std::uint32_t>::max();
    worst.x = worst.y = worst.z = std::numeric_limits<std::int32_t>::min();
    worst.o = 6283;
    worst.speed = 65535;
    batch.samples.assign(kMaxBatch, worst);
    auto line = EncodeBatch(std::numeric_limits<std::int64_t>::max(), 4294967295u, 20, batch);
    CHECK(line.size() < 16384);
}

LEEROY_TEST(OwnerMove_TheArmCommandIsTheSharedFixture)
{
    Leeroy::RegisterExtensionCommand(kOwnerMoveType);
    for (auto const& row : Rows())
    {
        if (row.at("kind") != "command")
            continue;
        auto const& msg = row.at("msg");
        auto decoded = Leeroy::DecodeCommand(msg.dump());
        CHECK(decoded.command.has_value());
        if (!decoded.command)
            continue;
        CHECK(decoded.command->type == Leeroy::CommandType::Extension);
        CHECK_EQ(decoded.command->extType, std::string(kOwnerMoveType));
        std::string error = "previous error";
        auto arm = ParseArm(decoded.command->raw, error);
        CHECK_EQ(arm.has_value(), row.at("valid").get<bool>());
        CHECK_EQ(error, arm ? std::string() : row.at("error").get<std::string>());
        if (arm)
            CHECK_EQ(arm->on, msg.at("on").get<bool>());
    }
    CHECK_EQ(std::string(kOwnerMoveType), "owner_move");
}

LEEROY_TEST(OwnerMove_ItRunsOnlyForTheMindThatArmedIt)
{
    ArmState on;
    on.enabled = true;
    on.moduleOn = true;
    on.owner = 1;
    on.armedSerial = 7;
    on.connected = true;
    on.serial = 7;
    CHECK_EQ(std::string(InactiveReason(on)), "");
    auto with = [&](auto change) { ArmState s = on; change(s); return std::string(InactiveReason(s)); };
    CHECK_EQ(with([](ArmState& s) { s.enabled = false; }), "off");
    CHECK_EQ(with([](ArmState& s) { s.moduleOn = false; }), "disabled");
    CHECK_EQ(with([](ArmState& s) { s.owner = 0; }), "no_owner");
    CHECK_EQ(with([](ArmState& s) { s.armedSerial = 0; }), "mind");
    CHECK_EQ(with([](ArmState& s) { s.connected = false; }), "mind");
    CHECK_EQ(with([](ArmState& s) { s.serial = 8; }), "mind");
}

LEEROY_TEST(OwnerMove_HelloListsTheFeature)
{
    auto features = json::parse(Leeroy::EncodeHello(1, 21, 0))["features"];
    CHECK(std::find(features.begin(), features.end(), "owner_move") != features.end());
}
