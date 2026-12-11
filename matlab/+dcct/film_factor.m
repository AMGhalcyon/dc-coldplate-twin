function f = film_factor(p, p_ref, n, n_Pr)
%FILM_FACTOR Film resistance relative to the reference, from Nu ~ Re^n Pr^n_Pr, h = Nu k/D (D21).
%   f = dcct.film_factor(p, p_ref, n, n_Pr)
%
%   (1/h)/(1/h_ref) at equal mass flow = (mu/mu_ref)^(n - n_Pr) (cp/cp_ref)^(-n_Pr)
%   (k/k_ref)^(n_Pr - 1).
%
%   Inputs:
%     p, p_ref  dcct.props structs (mu [Pa s], cp [J/(kg K)], k [W/(m K)]) at the stream mean
%               and at the reference
%     n         Reynolds exponent [-] (cdu.UA_flow_exponent)
%     n_Pr      Prandtl exponent [-] (cdu.Pr_exponent)
%   Output: f  resistance factor [-]; exactly 1 when p equals p_ref.
%   Python twin: dcct.physics.cdu_hx.film_factor.
    f = (p.mu / p_ref.mu)^(n - n_Pr) * (p.cp / p_ref.cp)^(-n_Pr) * (p.k / p_ref.k)^(n_Pr - 1);
end
