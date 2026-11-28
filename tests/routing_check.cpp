#include "Confluence.h"
#include "Muskingum.h"

#include <cmath>
#include <iostream>
#include <stdexcept>

void expectNear(double actual, double expected)
{
    if (!std::isfinite(actual) || std::abs(actual - expected) > 1e-12)
    {
        throw std::runtime_error("Expected " + std::to_string(expected)
            + ", got " + std::to_string(actual));
    }
}

void checkSubdivision(double dt, int segments, double weight)
{
    Muskingum routing(24.0, 0.4);
    State state;
    state.m_dt = dt;
    state.m_QU0 = 0.0;
    state.m_QU = 1.0;
    routing.SetState(&state);
    routing.calculate();
    routing.UpdateState(&state);

    const double travelTime = 24.0 / segments;
    const double denominator = dt / 2.0 + travelTime * (1.0 - weight);
    const double current = (dt / 2.0 - travelTime * weight) / denominator;
    const double previous = (dt / 2.0 + travelTime * weight) / denominator;
    const double storage = 1.0 - current - previous;

    double first = 1.0;
    double second = 0.0;
    for (int segment = 0; segment < segments; ++segment)
    {
        const double upstreamFirst = first;
        first *= current;
        second = current * second + previous * upstreamFirst + storage * first;
        expectNear(state.m_O[segment], first);
    }
    expectNear(state.m_O2, first);

    state.m_QU0 = 1.0;
    state.m_QU = 0.0;
    routing.SetState(&state);
    routing.calculate();
    routing.UpdateState(&state);
    expectNear(state.m_O2, second);
}

void checkIndependentSubbasins()
{
    State small;
    State large;
    small.m_F = 200.0;
    large.m_F = 400.0;
    small.m_QU = 8.0;
    large.m_QU = 2.0;
    Confluence routing(0.0, 0.0, 0.0, 0.5, 0.0);
    for (State* state : {&small, &large, &large, &small})
    {
        const double previous = state == &small ? 8.0 : 2.0;
        state->m_QU = previous;
        routing.SetState(state);
        routing.calculate();
        routing.UpdateState(state);
        expectNear(state->m_QU, previous / 2.0);
        expectNear(state->m_QU0, previous);
    }
}

int main()
{
    checkSubdivision(1.0, 5, 0.0);
    checkSubdivision(6.0, 4, 0.1);
    checkSubdivision(24.0, 1, 0.4);
    checkIndependentSubbasins();
    std::cout << "Muskingum subdivisions and independent subbasin states passed.\n";
}
