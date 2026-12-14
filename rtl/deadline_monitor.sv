// Checks every triggered reset pulse against its deadline.
//
// limit[a] is the last cycle (counted from the first dispatch cycle) in which
// ancilla a's pulse may start: gap + first_use[a] - pulse_length. The
// compiler writes it through the lim_* port, indexed by the tag the engine
// gives the ancilla (its index, or its dispatch slot in a fixed-order build).
// `miss` is sticky for the round; miss_id names the first late ancilla
// (lowest unit number on a tie).
module deadline_monitor #(
    parameter int N_ANC   = 8,
    parameter int N_UNITS = 1,
    parameter int ID_W    = 3,
    parameter int T_W     = 8
) (
    input  logic                    clk,
    input  logic                    rst_n,
    input  logic                    lim_we,
    input  logic [ID_W-1:0]         lim_addr,
    input  logic [T_W-1:0]          lim_data,
    input  logic                    start,
    input  logic [N_UNITS-1:0]      trig,
    input  logic [N_UNITS*ID_W-1:0] trig_id,
    output logic                    miss,
    output logic [ID_W-1:0]         miss_id,
    output logic [T_W-1:0]          t_now
);
    logic [T_W-1:0] limit [0:N_ANC-1];

    always_ff @(posedge clk) begin
        if (lim_we) limit[lim_addr] <= lim_data;
    end

    logic             late_any;
    logic [ID_W-1:0]  late_id;
    always_comb begin
        late_any = 1'b0;
        late_id  = '0;
        for (int u = N_UNITS - 1; u >= 0; u--) begin
            if (trig[u] && (t_now > limit[trig_id[u*ID_W +: ID_W]])) begin
                late_any = 1'b1;
                late_id  = trig_id[u*ID_W +: ID_W];
            end
        end
    end

    always_ff @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            t_now   <= '0;
            miss    <= 1'b0;
            miss_id <= '0;
        end else if (start) begin
            t_now   <= '0;
            miss    <= 1'b0;
            miss_id <= '0;
        end else begin
            if (t_now != '1) t_now <= t_now + T_W'(1);
            if (late_any && !miss) begin
                miss    <= 1'b1;
                miss_id <= late_id;
            end
        end
    end
endmodule
