// Offline hourly kernel for the frozen Kraken grid experiment.
// Prices are tick counts, inventory is in 1e-8 coins and USD is in 1e-4 dollars.
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <deque>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <string>
#include <vector>

namespace {
using I = std::int64_t;
using Wide = __int128;
constexpr I usd = 10000, capital = 2500 * usd;
constexpr int horizon = 720;
void require(bool ok) {
    if (!ok) throw std::runtime_error("invalid tape, order or ledger");
}

I rounded(Wide n, I d) { return (n + d / 2) / d; }
I ceil_div(I n, I d) { return (n + d - 1) / d; }
struct Bar { I open, high, low, close, volume; };
struct Tier { I volume, assets, bp; };
struct Market {
    std::string coin;
    I scale, minimum, precision;
    std::vector<Bar> tape;
    std::vector<bool> rising;
    std::vector<int> volatility;

    // Index h represents the decision before h opens. A gap clears both histories.
    void prepare() {
        rising.resize(tape.size());
        volatility.resize(tape.size(), -1);
        I sum = 0;
        int run = 0;
        for (int h = 1; h < int(tape.size()); ++h) {
            I last = tape[h-1].close;
            if (!last) {
                sum = run = 0;
                continue;
            }
            sum += last;
            if (++run > 168) sum -= tape[h-169].close;
            rising[h] = run >= 168 && last * 168 > sum;
            if (run < 25) continue;
            double mean = 0, m2 = 0;
            for (int i=0; i<24; ++i) {
                I prev = tape[h-25+i].close;
                double change = double(tape[h-24+i].close - prev) / prev;
                double delta = change - mean;
                mean += delta / (i+1);
                m2 += delta * (change - mean);
            }
            const double bp = 15000 * std::sqrt(m2 / 24);
            volatility[h] = int(std::ceil(std::min(bp, double(std::numeric_limits<int>::max()))));
        }
    }

    bool eligible(I price, I qty) const {
        return qty >= minimum && Wide(price) * qty >= Wide(scale) * 50000000;
    }
    I cost(I price, I qty) const {
        return rounded(Wide(price) * qty, scale * usd);
    }
    I fee(I price, I qty, I bp) const {
        // Round at the pair's cost precision first, then USD ledger precision.
        I subunits = rounded(Wide(price) * qty * bp, scale * (1000000000000LL / precision));
        return rounded(subunits, precision / usd);
    }
    I size(I price, I funds) const {
        // Reserve one ledger tick for independent rounding of fee and cost.
        if (funds <= 1 || price <= 0) return 0;
        return Wide(funds - 1) * scale * 100000000 / (price * 10040);
    }
};

enum class Policy { Fixed, Inventory, Trend, Combined, Volatility, Pool };
struct Case {
    std::string key;
    Policy policy;
    bool diagnostics;
    I reserve;
    int slots, gap, target, through, portion, cap;
    std::vector<int> markets;
};
struct Slot {
    I balance = 0, qty = 0, basis = 0, original = 0, entry = 0;
    int since = -1, tier = 0;
};
struct Order {
    bool ask;
    int slot;
    I price, qty, original;
    unsigned mask;
};
struct Holding {
    std::array<Slot,3> slots;
    struct Residual { int slot; Slot lot; };
    std::deque<Residual> pool;
    std::array<I,3> tied{};
    I anchor = 0, mark = 0;
    int last_gap = 0;
    std::array<I,3> bids{};
    int last_buy = -1;
    bool hold_done = false;
    double pending = 0;
    int pending_sign = 0, pending_n = 0;
    // Track the age of individual hold purchases, including small top-ups.
    std::vector<std::pair<int,I>> held;
};
struct Stats {
    I cash = capital, fees = 0, turnover = 0, realized = 0;
    I fills = 0, partials = 0, rejected = 0, cycles = 0, bids = 0, orders = 0;
    I two = 0, full = 0, underwater = 0, stale = 0, marks = 0;
    I transfers = 0, pool_sells = 0, pool_sale = 0;
    I filtered_bids = 0, scaled_bids = 0, wider_hours = 0;
    double sub_qty = 0, done_qty = 0, submitted = 0, executed = 0, markouts = 0;
    double equity = capital, peak = capital, drawdown = 0;
    std::vector<double> daily;
    std::vector<int> tier_hours;
};

class Replay {
    const Case& c;
    const std::vector<Tier>& tiers;
    const std::vector<Market>& markets;
    std::ostream& log;
    std::vector<Holding> books;
    // Only market observations include history before the trading clock.
    const int warmup;
    Stats s;
    I allocation, rolling = 0, peak_volume = 0;
    int hour = 0, level = 0;
    std::array<I,horizon> history{};

    void ladder(Holding& b, int gap, bool flat) const {
        I step = 10000 + gap;
        Wide cube = Wide(step) * step * step, den = 1000000000000LL;
        bool reset = flat && (!b.anchor || b.mark * cube < b.anchor * den ||
                              b.mark * den > b.anchor * cube);
        if (reset) b.anchor = b.mark;
        if (!reset && b.last_gap == gap) return;
        b.last_gap = gap;
        Wide up = b.anchor, down = 1;
        for (I& price : b.bids) {
            up *= 10000;
            down *= step;
            price = up / down;
        }
    }

    I ask_price(const Slot& a, I mark) const {
        return ceil_div(std::max(a.entry * (10000+c.target), mark * 10015), 10000);
    }

    // Detach lots from quote slots without manufacturing a sale or restoring cash.
    void detach(const Market& m, Holding& b) {
        for (int i=0; i<3; ++i) {
            Slot& a = b.slots[i];
            if (!a.qty || m.eligible(ask_price(a,b.mark),a.qty)) continue;
            Holding::Residual item{i,a};
            auto it = std::lower_bound(b.pool.begin(),b.pool.end(),item,
                [](const auto& x,const auto& y) {
                    if (x.lot.since != y.lot.since) return x.lot.since < y.lot.since;
                    return x.slot < y.slot;
                });
            b.pool.insert(it,item);
            ++s.transfers;
            b.tied[i] += a.basis;
            I balance = a.balance;
            a = Slot{};
            a.balance = balance;
        }
    }

    // Build prices and reserve quantity before seeing this hour's open, range or volume.
    int quote(const Market& m, Holding& b, std::array<Order,4>& orders) {
        int n = 0;
        if (c.slots == 1) {
            if (b.hold_done) return 0;
            Slot& a = b.slots[0];
            I p = b.mark * 9985 / 10000, q = m.size(p, a.balance);
            if (m.eligible(p,q)) {
                if (!a.original) a.original = q;
                orders[n++] = {false,0,p,q,a.original,1};
            } else {
                b.hold_done = true;
            }
            return n;
        }
        if (c.policy == Policy::Pool) detach(m,b);
        int occupied = 0;
        for (const auto& a : b.slots) occupied += a.qty > 0;
        int gap = c.gap;
        bool enabled = true;
        if (c.policy == Policy::Trend || c.policy == Policy::Combined)
            enabled = m.rising[warmup + hour];
        if (c.policy == Policy::Volatility) {
            int width = m.volatility[warmup + hour];
            enabled = width >= 0;
            gap = std::clamp(width, c.gap, 3*c.gap);
            s.wider_hours += gap > c.gap;
        }
        if (enabled || c.policy != Policy::Volatility)
            ladder(b,gap,!occupied && b.pool.empty());
        Order pool{true,3,0,0,0,0};
        for (const auto& x : b.pool) {
            pool.price = std::max(pool.price,ask_price(x.lot,b.mark));
            pool.qty += x.lot.qty;
            pool.original += x.lot.original;
        }
        for (int i = 0; i < 3; ++i) {
            const Slot& a = b.slots[i];
            if (a.qty) {
                I p = ask_price(a,b.mark);
                if (m.eligible(p,a.qty)) {
                    orders[n++] = {true,i,p,a.qty,a.original,1u<<i};
                } else {
                    require(c.policy != Policy::Pool);
                    pool.mask |= 1u<<i;
                    pool.slot = std::min(i,pool.slot);
                    pool.price = std::max(pool.price,p);
                    pool.qty += a.qty;
                    pool.original += a.original;
                }
            } else {
                I p = b.bids[i];
                if (!p || p >= b.mark || (i && p == b.bids[i-1])) continue;
                I funds = std::min(allocation-b.tied[i],a.balance);
                bool scale = occupied && (c.policy == Policy::Inventory || c.policy == Policy::Combined);
                if (scale) funds = funds * (3-occupied) / 3;
                I q = m.size(p,funds);
                if (!m.eligible(p,q)) continue;
                if (!enabled) {
                    ++s.filtered_bids;
                    continue;
                }
                s.scaled_bids += scale;
                orders[n++] = {false,i,p,q,q,1u<<i};
            }
        }
        if (m.eligible(pool.price,pool.qty)) orders[n++] = pool;
        std::sort(orders.begin(),orders.begin()+n,[](const Order& x,const Order& y){
            if (x.ask != y.ask) return x.ask < y.ask;
            if (x.price == y.price) return x.slot < y.slot;
            return x.ask ? x.price < y.price : x.price > y.price;
        });
        return n;
    }

    void sell(Holding& b, const Order& o, I q, I proceeds) {
        // Allocate a pooled execution FIFO and give the final slot the rounding remainder.
        bool detached = o.slot == 3;
        if (detached) {
            ++s.pool_sells;
            s.pool_sale += proceeds;
        }
        while (q) {
            int first = -1;
            if (detached) {
                require(!b.pool.empty());
                first = b.pool.front().slot;
            } else for (int i=0;i<3;++i) {
                if (!(o.mask & (1u<<i)) || !b.slots[i].qty) continue;
                if (first < 0 || b.slots[i].since < b.slots[first].since) first=i;
            }
            require(first>=0);
            Slot& a = detached ? b.pool.front().lot : b.slots[first];
            require(a.since<hour && o.price*10000 >= a.entry*(10000+c.target));
            I part = std::min(q,a.qty);
            I net = rounded(Wide(proceeds)*part,q);
            I released = rounded(Wide(a.basis)*part,a.qty);
            a.qty -= part;
            a.basis -= released;
            b.slots[first].balance += net;
            if (detached) {
                b.tied[first] -= released;
                require(b.tied[first] >= 0);
            }
            s.realized += net - released;
            if (!a.qty) ++s.cycles;
            log << ' ' << first << ':' << part << ':' << a.tier+1 << ':' << a.entry
                << ':' << released << ':' << net;
            if (c.policy == Policy::Pool) log << ':' << a.since;
            if (detached && !a.qty) b.pool.pop_front();
            q -= part;
            proceeds -= net;
        }
        require(!proceeds);
    }

    void fill(const Market& m, Holding& b, const Order& o, I q, bool split) {
        I cost = m.cost(o.price,q), fee = m.fee(o.price,q,tiers[level].bp);
        require(q>0 && q<=o.qty && cost>=fee);
        ++s.fills;
        s.partials += q < o.qty;
        s.turnover += cost;
        s.fees += fee;
        s.executed += double(q)*o.price/m.scale;
        b.pending += (o.ask ? -1. : 1.) / o.price;
        b.pending_sign += o.ask ? -1 : 1;
        ++b.pending_n;
        log << c.key << ' ' << hour << ' ' << m.coin << ' ' << (o.ask?'S':'B')
            << ' ' << o.slot << ' ' << o.price << ' ' << q << ' ' << cost << ' '
            << fee << ' ' << level+1 << ' ' << o.qty << ' ' << o.original << ' ' << split;
        if (o.ask) {
            sell(b,o,q,cost-fee);
            s.cash += cost-fee;
        } else {
            Slot& a = b.slots[o.slot];
            require((!a.qty || c.slots==1) && cost+fee<=a.balance);
            a.qty += q;
            a.balance -= cost+fee;
            a.basis += cost+fee;
            if (a.since<0 || c.slots==3) a.since=hour;
            a.entry=o.price;
            a.tier=level;
            if (c.slots==3) a.original=q;
            else {
                b.held.emplace_back(hour,cost+fee);
                // A completed allocation must not wake up after a price decline.
                b.hold_done = !m.eligible(o.price,m.size(o.price,a.balance));
            }
            b.last_buy=hour;
            ++s.bids;
            s.cash -= cost+fee;
            require(s.cash >= c.reserve);
        }
        log << '\n';
    }

    void match(const Market& m, Holding& b, const Bar& bar) {
        std::array<Order,4> orders{};
        const int n = quote(m,b,orders);
        if (!n) return;
        bool split = orders[0].ask != orders[n-1].ask;
        I cap = Wide(bar.volume) * c.cap / (split ? 20000 : 10000);
        I room[] = {cap,cap};
        for (int i=0;i<n;++i) {
            const auto& o=orders[i];
            ++s.orders;
            s.submitted += double(o.qty)*o.price/m.scale;
            s.sub_qty += o.qty;
            if (o.ask ? o.price<=bar.open : o.price>=bar.open) {
                ++s.rejected;
                continue;
            }
            if (o.ask ? bar.high*10000 <= o.price*(10000+c.through)
                      : bar.low*10000 >= o.price*(10000-c.through)) continue;
            I q = std::min({room[o.ask],o.qty,ceil_div(o.original*c.portion,100)});
            if (q>0) {
                room[o.ask]-=q;
                s.done_qty+=q;
                fill(m,b,o,q,split);
            }
        }
    }

    void step() {
        const int idx = hour % horizon;
        rolling -= history[idx];
        require(rolling>=0);
        level=0;
        for (int i=1; i<int(tiers.size()); ++i) {
            if (rolling>=tiers[i].volume || (tiers[i].assets>=0 && s.equity>=tiers[i].assets))
                level=i;
        }
        ++s.tier_hours[level];
        I before = s.turnover;
        bool stale=false,full=!books.empty();
        double inv=0;
        for (int j=0;j<int(books.size());++j) {
            const Market& m=markets[c.markets[j]];
            Holding& b=books[j];
            const int h=warmup+hour;
            const Bar& bar=m.tape[h];
            if (bar.close) {
                // The signed one-hour markout uses the following completed close.
                s.markouts += b.pending*bar.close-b.pending_sign;
                s.marks += b.pending_n;
            } else stale=true;
            b.pending=b.pending_sign=b.pending_n=0;
            if (bar.close && h && m.tape[h-1].close) match(m,b,bar);
            if (bar.close) b.mark=bar.close;
            for (const auto& x:b.pool) inv+=double(x.lot.qty)*b.mark/(m.scale*10000.);
            for (int k=0;k<c.slots;++k) {
                const Slot& a=b.slots[k];
                if (!a.qty) full=false;
                inv+=double(a.qty)*b.mark/(m.scale*10000.);
            }
        }
        history[idx]=s.turnover-before;
        rolling+=history[idx];
        peak_volume=std::max(peak_volume,rolling);
        s.stale+=stale;
        s.full+=full;
        s.equity=s.cash+inv;
        s.peak=std::max(s.peak,s.equity);
        s.drawdown=std::max(s.drawdown,100*(1-s.equity/s.peak));
        s.underwater+=s.equity<s.peak;
    }

public:
    Replay(const Case& spec,const std::vector<Tier>& table,
           const std::vector<Market>& inputs,std::ostream& stream,int prefix)
        : c(spec),tiers(table),markets(inputs),log(stream),books(c.markets.size()),warmup(prefix) {
        s.tier_hours.resize(tiers.size());
        allocation=books.empty()?0:(capital-c.reserve)/(c.slots*I(books.size()));
        for (int j=0;j<int(books.size());++j) {
            auto& b=books[j];
            if (warmup) b.mark=markets[c.markets[j]].tape[warmup-1].close;
            for (int k=0;k<c.slots;++k) b.slots[k].balance=allocation;
        }
    }

    void run(int hours) {
        I prev=0;
        for (;hour<hours;++hour) {
            step();
            if (hour%24==23 || hour==hours-1) {
                s.daily.push_back(s.equity/usd);
                s.two+=s.fills-prev>=2;
                prev=s.fills;
            }
        }
        I basis=0, trapped=0, dust=0, oldest=0, balance=capital, last=0;
        I pool_cost=0, pool_lots=0;
        bool stale_end=false;
        for (int j=0;j<int(books.size());++j) {
            const Market& m=markets[c.markets[j]];
            const Holding& b=books[j];
            stale_end |= !m.tape.back().close;
            last=std::max(last,I(b.last_buy+1));
            for (auto [h,amount]:b.held) if (hours-1-h>horizon) trapped+=amount;
            I pooled=0, residual=0;
            std::array<I,3> tied{};
            for (const auto& x:b.pool) {
                I age = hours-1-x.lot.since;
                oldest=std::max(oldest,age);
                if (age>horizon) trapped+=x.lot.basis;
                tied[x.slot]+=x.lot.basis;
                pooled+=x.lot.basis;
                residual+=x.lot.qty;
                ++pool_lots;
            }
            require(tied==b.tied);
            if (!m.eligible(b.mark,residual)) dust+=pooled;
            pool_cost+=pooled;
            basis+=pooled;
            for (int k=0;k<c.slots;++k) {
                const Slot& a=b.slots[k];
                balance+=a.balance-allocation;
                if (!a.qty) { require(!a.basis); continue; }
                I age=hours-1-a.since;
                oldest=std::max(oldest,age);
                basis+=a.basis;
                if (c.slots==3 && age>horizon) trapped+=a.basis;
                if (!m.eligible(b.mark,a.qty)) dust+=a.basis;
            }
        }
        require(balance==s.cash && s.cash+basis==capital+s.realized && trapped<=basis);
        auto field=[](const char* key,double number) {
            std::cout << ",\"" << key << "\":" << number;
        };
        std::cout << "{\"case_id\":\"" << c.key << "\"";
        field("cash_usd",s.cash/double(usd));
        field("inventory_usd",(s.equity-s.cash)/usd);
        field("open_cost_usd",basis/double(usd));
        field("realized_usd",s.realized/double(usd));
        field("fees_usd",s.fees/double(usd));
        field("trapped_usd",trapped/double(usd));
        field("dust_cost_usd",dust/double(usd));
        field("oldest_hours",oldest);
        field("last_buy_hour",last);
        field("turnover_usd",s.turnover/double(usd));
        field("peak_volume_usd",peak_volume/double(usd));
        field("end_volume_usd",rolling/double(usd));
        field("max_drawdown_pct",s.drawdown);
        field("underwater_hours",s.underwater);
        field("full_hours",s.full);
        field("stale_hours",s.stale);
        field("stale_end",stale_end);
        field("quotes",s.orders);
        field("rejections",s.rejected);
        field("buys",s.bids);
        field("fills",s.fills);
        field("partials",s.partials);
        field("cycles",s.cycles);
        field("days_two_fills",s.two);
        field("markout_count",s.marks);
        field("markout_bp",s.marks ? 10000*s.markouts/s.marks : 0);
        field("quantity_fill_pct",s.sub_qty ? 100*s.done_qty/s.sub_qty : 0);
        field("notional_fill_pct",s.submitted ? 100*s.executed/s.submitted : 0);
        if (c.diagnostics) {
            field("pool_transfers",s.transfers);
            field("pool_sells",s.pool_sells);
            field("pool_open_lots",pool_lots);
            field("pool_cost_usd",pool_cost/double(usd));
            field("pool_sale_usd",s.pool_sale/double(usd));
            field("filtered_bids",s.filtered_bids);
            field("scaled_bids",s.scaled_bids);
            field("wider_hours",s.wider_hours);
        }
        std::cout << ",\"tier_hours\":[";
        for (int i=0;i<int(tiers.size());++i) std::cout << (i?",":"") << s.tier_hours[i];
        std::cout << "],\"daily\":[";
        for (int i=0;i<int(s.daily.size());++i) std::cout << (i?",":"") << s.daily[i];
        std::cout << "]}\n";
    }
};
} // namespace

int main(int argc,char** argv) {
    if (argc!=4 && (argc!=5 || std::string(argv[4])!="168")) return 2;
    const int warmup=argc==5 ? 168 : 0;
    std::ifstream data(argv[1]), specs(argv[2]);
    std::ofstream log(argv[3]);
    std::cout << std::setprecision(16);
    int hours,n,count;
    require(bool(data>>hours>>n>>count) && hours>warmup && n>0 && count==17 && log);
    std::vector<Tier> table(count);
    for (auto& t:table) require(bool(data>>t.volume>>t.assets>>t.bp));
    std::vector<Market> markets(n);
    for (auto& m:markets) {
        require(bool(data>>m.coin>>m.scale>>m.minimum>>m.precision));
        m.tape.resize(hours);
        for (auto& x:m.tape) require(bool(data>>x.open>>x.high>>x.low>>x.close>>x.volume));
        m.prepare();
    }
    Case c;
    while (specs>>c.key) {
        int num;
        std::string mode;
        require(bool(specs>>mode>>c.reserve>>c.slots>>c.gap>>c.target>>c.through>>c.portion>>c.cap>>num));
        c.diagnostics = mode != "legacy";
        c.policy = Policy::Fixed;
        if (mode == "inventory") c.policy = Policy::Inventory;
        else if (mode == "trend") c.policy = Policy::Trend;
        else if (mode == "combined") c.policy = Policy::Combined;
        else if (mode == "volatility") c.policy = Policy::Volatility;
        else if (mode == "pool") c.policy = Policy::Pool;
        else require(mode=="legacy" || mode=="reference" || mode=="cash" || mode=="specialist");
        require(c.reserve >= 0 && c.reserve <= capital/usd);
        c.reserve *= usd;
        require((num==0 && c.slots==0) || (num>0 && num<=n && (c.slots==1 || c.slots==3)));
        c.markets.resize(num);
        for (int& i:c.markets) require(bool(specs>>i) && i>=0 && i<n);
        Replay(c,table,markets,log,warmup).run(hours-warmup);
    }
    log.flush();
    std::cout.flush();
    require(specs.eof() && log && std::cout);
}
