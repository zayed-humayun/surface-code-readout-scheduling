// Feedback engine plus deadline monitor: the block a qubit controller would
// instantiate next to its readout demodulators.
module fb_top #(
    parameter int N_ANC        = 8,
    parameter int N_UNITS      = 1,
    parameter int F1           = 4,
    parameter int F0           = 1,
    parameter int PROGRAMMABLE = 1,
    parameter int ID_W         = (N_ANC > 1) ? $clog2(N_ANC) : 1,
    parameter int T_W          = 8,
    parameter logic [N_ANC*ID_W-1:0] FIXED_ORDER = '0
) (
    input  logic                     clk,
    input  logic                     rst_n,
    input  logic                     ord_we,
    input  logic [ID_W-1:0]          ord_addr,
    input  logic [ID_W-1:0]          ord_data,
    input  logic                     lim_we,
    input  logic [ID_W-1:0]          lim_addr,
    input  logic [T_W-1:0]           lim_data,
    input  logic                     start,
    input  logic [N_ANC-1:0]         results,
    output logic                     active,
    output logic                     round_done,
    output logic [N_UNITS-1:0]       trig,
    output logic [N_UNITS*ID_W-1:0]  trig_id,
    output logic                     miss,
    output logic [ID_W-1:0]          miss_id
);
    // Trace and time outputs are for verification only.
    /* verilator lint_off UNUSEDSIGNAL */
    logic                     disp_valid;
    logic [ID_W-1:0]          disp_id;
    logic [(N_UNITS > 1 ? $clog2(N_UNITS) : 1)-1:0] disp_unit;
    logic [T_W-1:0]           t_now;
    /* verilator lint_on UNUSEDSIGNAL */

    fb_engine #(
        .N_ANC(N_ANC), .N_UNITS(N_UNITS), .F1(F1), .F0(F0),
        .PROGRAMMABLE(PROGRAMMABLE), .ID_W(ID_W), .FIXED_ORDER(FIXED_ORDER)
    ) engine (
        .clk(clk), .rst_n(rst_n),
        .ord_we(ord_we), .ord_addr(ord_addr), .ord_data(ord_data),
        .start(start), .results(results), .active(active), .round_done(round_done),
        .trig(trig), .trig_id(trig_id),
        .disp_valid(disp_valid), .disp_id(disp_id), .disp_unit(disp_unit)
    );

    deadline_monitor #(.N_ANC(N_ANC), .N_UNITS(N_UNITS), .ID_W(ID_W), .T_W(T_W)) monitor (
        .clk(clk), .rst_n(rst_n),
        .lim_we(lim_we), .lim_addr(lim_addr), .lim_data(lim_data),
        .start(start), .trig(trig), .trig_id(trig_id),
        .miss(miss), .miss_id(miss_id), .t_now(t_now)
    );
endmodule
