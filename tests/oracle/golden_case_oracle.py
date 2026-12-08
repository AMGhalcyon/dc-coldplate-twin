import math
import CoolProp.CoolProp as CP

def props(fluid, T_C, P=200e3):
    T = T_C + 273.15
    return (CP.PropsSI("D", "T", T, "P", P, fluid), CP.PropsSI("C", "T", T, "P", P, fluid),
            CP.PropsSI("L", "T", T, "P", P, fluid), CP.PropsSI("V", "T", T, "P", P, fluid))

def fRe_fanning(a):
    return 24*(1 - 1.3553*a + 1.9467*a**2 - 1.7012*a**3 + 0.9564*a**4 - 0.2537*a**5)

def Nu_H1(a):
    return 8.235*(1 - 2.0421*a + 3.0853*a**2 - 2.4765*a**3 + 1.0578*a**4 - 0.1861*a**5)

def R_base_lee(A_s, A_p, t, k, h_eff):
    r1, r2 = math.sqrt(A_s/math.pi), math.sqrt(A_p/math.pi)
    eps, tau, Bi = r1/r2, t/r2, h_eff*r2/k
    lam = math.pi + 1/(eps*math.sqrt(math.pi))
    Phi = (math.tanh(lam*tau) + lam/Bi)/(1 + (lam/Bi)*math.tanh(lam*tau))
    psi = (eps*tau + (1 - eps)*Phi)/math.sqrt(math.pi)
    return psi/(math.sqrt(math.pi)*k*r1)

def golden():
    W = L = 0.060; w_c, w_f, H_c, t_b, k_s = 0.30e-3, 0.20e-3, 3.0e-3, 2.0e-3, 390.0
    Q, T_in, V_lpm = 1400.0, 35.0, 2.0
    R_jc, Rpp_TIM, A_src = 0.010, 0.03e-4, 0.040*0.040
    rho, cp, k, mu = props("INCOMP::MPG[0.25]", 40.0)
    Pr = cp*mu/k
    N = int(W/(w_c + w_f)); A_ch = w_c*H_c
    Dh = 2*w_c*H_c/(w_c + H_c); a = min(w_c, H_c)/max(w_c, H_c)
    Vdot = V_lpm/60000; mdot = rho*Vdot; v = Vdot/(N*A_ch)
    Re = rho*v*Dh/mu; Gz = Dh/L*Re*Pr
    Nu = Nu_H1(a) + 0.0668*Gz/(1 + 0.04*Gz**(2/3)); h = Nu*k/Dh
    m = math.sqrt(2*h/(k_s*w_f)); eta = math.tanh(m*H_c)/(m*H_c)
    R_conv = 1/(h*N*L*(w_c + 2*eta*H_c)); R_cal = 1/(mdot*cp)
    R_base = R_base_lee(A_src, W*L, t_b, k_s, 1/(R_conv*W*L))
    R_TIM = Rpp_TIM/A_src
    R_tot = R_jc + R_TIM + R_base + R_conv + R_cal
    dp = 4*(fRe_fanning(a)/Re)*(L/Dh)*rho*v**2/2
    return dict(Re=Re, h=h, R_conv=R_conv, R_cal=R_cal, R_base=R_base, R_TIM=R_TIM,
                R_total=R_tot, T_j=T_in + Q*R_tot, dp_channels_Pa=dp)

if __name__ == "__main__":
    for key, val in golden().items():
        print(f"{key:>16}: {val:.6g}")
