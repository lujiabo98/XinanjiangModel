#include "Muskingum.h"

#include <algorithm>
#include <climits>
#include <cmath>
#include <limits>
#include <sstream>
#include <stdexcept>

void Muskingum::SetParmameter(const Parameter* parameter)
{
	KE = parameter->m_KE;

	XE = parameter->m_XE;
}

void Muskingum::SetState(const State* state)
{
	I1 = state->m_QU0;

	I2 = state->m_QU;

	O = state->m_O;

	dt = state->m_dt;
}

void Muskingum::UpdateState(State* state)
{
	state->m_O = O;

	state->m_O2 = O2;
}

void Muskingum::calculate()
{
	if (!std::isfinite(KE) || KE <= 0.0 || !std::isfinite(XE) || XE < 0.0 || XE > 0.5)
	{
		throw std::runtime_error("Muskingum requires KE > 0 hours and 0 <= XE <= 0.5.");
	}

	// With KL = KE/N and XL = (1 - N*a)/2, the coefficient
	// constraints give 1/(r+a) <= N, N*a <= 1, and N*(r-a) <= 1.
	const double r = dt / KE;
	const double a = 1.0 - 2.0 * XE;
	const double lower = std::max(1.0, std::ceil(std::nextafter(1.0 / (r + a), 0.0)));
	const double upperFactor = std::max(a, r - a);
	const double upper = std::min(static_cast<double>(INT_MAX),
		std::floor(std::nextafter(1.0 / upperFactor, std::numeric_limits<double>::infinity())));
	if (lower > upper)
	{
		std::ostringstream message;
		message << "No Muskingum subdivision gives nonnegative coefficients for KE="
			<< KE << " h, XE=" << XE << ", dt=" << dt << " h.";
		throw std::runtime_error(message.str());
	}

	N = static_cast<int>(std::max(lower, std::min(upper, std::round(KE / dt))));
	KL = KE / N;
	XL = std::max(0.0, 0.5 - N * (1.0 - 2.0 * XE) / 2.0);

	const double denominator = 0.5 * dt + KL - KL * XL;
	C0 = (0.5 * dt - KL * XL) / denominator;
	C1 = (0.5 * dt + KL * XL) / denominator;
	C2 = (-0.5 * dt + KL - KL * XL) / denominator;
	if (C0 < 0.0 || C2 < 0.0)
	{
		// A bound may differ from the coefficient arithmetic by roundoff.
		C0 = std::max(0.0, C0);
		C2 = std::max(0.0, C2);
		const double sum = C0 + C1 + C2;
		C0 /= sum;
		C1 /= sum;
		C2 /= sum;
	}
	if (!O)
	{
		O = new double[N];  //创建存储单元流域在子河段出口断面的出流量的动态数组
		
		for (int n = 0; n < N; n++)
		{
			O[n] = 0.0;    //单元流域在子河段出口断面的出流量为0
		}
	}
	
	for (int n = 0; n < N; n++)
	{
		O1 = O[n];   //子河段时段初出流量

		O2 = C0 * I2 + C1 * I1 + C2 * O1;   //计算时段末单元流域在子河段出口断面的出流量，m3/s

		O[n] = O2;   //更新子河段时段初出流量

		I1 = O1;    //上一河段时段初出流为下一河段时段初入流

		I2 = O2;    //上一河段时段末出流为下一河段时段末入流
	}
}

Muskingum::Muskingum(double ke, double xe, double kl, double xl, 
	int n, double c0, double c1, double c2,
	double i1, double i2, double o1, 
	double o2, double* o, double dt_)
{
	KE = ke;

	XE = xe;

	KL = kl;

	XL = xl;

	N = n;

	C0 = c0;

	C1 = c1;

	C2 = c2;

	I1 = i1;

	I2 = i2;

	O1 = o1;

	O2 = o2;

	O = o;

	dt = dt_;
}

Muskingum::~Muskingum()
{

}