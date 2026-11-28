#pragma once

#include "Controls.h"
#include "render/BeamGeometry.h"
#include "signal/Clock.h"
#include "signal/Engine.h"
#include "signal/Modulation.h"

#include <FFGLSDK.h>

#include <mutex>
#include <string>

namespace vectrix
{
/**
	An oscillator, a pedalboard and a cathode ray tube in X/Y mode.

	## The one idea

	**This models a route, not a look.** Everything on the screen is where a
	single electron beam was and how long it lingered there. The bright
	turnarounds, the ghost repeats, the halo, the rounded corners of a square are
	all **consequences** of what the signal does on its way to the yoke. If you
	are ever tempted to draw one of them directly, stop: either it already falls
	out of the chain, or the chain is wrong somewhere and that is the bug.

	The rule is made arithmetic in two places, and both are worth knowing before
	changing anything:

	- In the renderer, `1/v` brightness is never computed. A fixed quantum of
	  energy is deposited per *sample interval* and spread over whatever screen
	  distance the beam covered in that interval, so brightness proportional to
	  dwell time is what "equal energy per unit time" *means* rather than a term
	  applied on top.
	- In the signal chain, sources are geometry and brightness is physics. A
	  source never modulates `z` to make something look bright. Corner
	  brightening comes from the slew limiter and the deflection amplifier's
	  bandwidth, which is where a real machine puts them.

	The cheapest demonstration that the rule is being obeyed is Blank on Retrace:
	saw against saw becomes a clean raster because the beam is genuinely *cut
	off* during flyback, not because anything decided not to draw the flyback
	line.

	## Both plugins are this class

	The source generates its own signal over its own tube; the effect paints the
	incoming clip on the tube face and can also derive its path from that clip.
	They differ by a constructor flag, an input count, and one forced parameter
	-- little enough that keeping them as one class is what stops them drifting
	apart. Both declare an identical parameter list so that a composition can be
	moved between them without the numbering shifting underneath it.
*/
class VectrixPlugin : public CFFGLPlugin
{
public:
	/// Preset test hooks for `vxtest --hosts`: the ParamIDs a preset drives, in
	/// presets::Param order, and the id of the Preset choice itself.
	static const unsigned int* PresetParamIDsForTest( int& count );
	static unsigned int PresetIDForTest();

	/// Declare the host clock's unit for the offline harness.
	void SetClockScaleForTest( double scale ) { clock.SetScaleForTest( scale ); }
	/// The trace source, for the offline harness: its strokes and its CPU half.
	TraceSource& TraceForTest() { return engine.Trace(); }

	explicit VectrixPlugin( bool overInput );
	~VectrixPlugin() override = default;

	FFResult InitGL( const FFGLViewportStruct* viewPort ) override;
	FFResult ProcessOpenGL( ProcessOpenGLStruct* pGL ) override;
	FFResult DeInitGL() override;

	FFResult SetFloatParameter( unsigned int index, float value ) override;
	float GetFloatParameter( unsigned int index ) override;

	/// What a control's value MEANS, in the units it is really in.
	///
	/// Resolume shows this instead of the raw 0..1, and FFGL offers no other
	/// per-parameter text -- there is no tooltip opcode, so this is the only
	/// place a control can explain itself. Asked for from the outside (#8).
	///
	/// Every number here is read back off `Resolve()`, the same call the engine
	/// is driven from, rather than recomputed. That is deliberate: a display
	/// that re-derives its own value is a second copy of the mapping, and the
	/// two drift the first time somebody changes a range.
	char* GetParameterDisplay( unsigned int index ) override;

	/// The value with no unit, and the fallback before the first frame.
	char* PlainDisplay( unsigned int index );
	FFResult SetTextParameter( unsigned int index, const char* value ) override;
	char* GetTextParameter( unsigned int index ) override;
	FFResult SetTime( double time ) override;

	//---------------------------------------------------------------------
	// There is deliberately no separate "render one frame offline" entry
	// point.
	//
	// There was one, and `tools/vxtest` did not use it: it never advanced the
	// clock and never read the spectrum, so through it the transport was
	// frozen, both LFOs stood still and all four modulation slots read zero.
	// A harness built on it would have reported thirteen live controls as
	// dead. The harness drives `ProcessOpenGL` instead -- the real host
	// sequence -- and is deterministic because it drives `SetTime` from its
	// own frame counter. A second entry point would only ever be a second
	// thing to keep in step with this one.
	//---------------------------------------------------------------------

private:
	void declareParameters();

	/// Hide the source groups that the current Source cannot reach.
	///
	/// SPIKE: is runtime visibility honoured by Resolume? FFGL 2.2 says a
	/// plugin may change a parameter's visibility and raise
	/// FF_EVENT_FLAG_VISIBILITY; nothing in this fleet has ever proved a host
	/// acts on it. Everything else about rationalising this list depends on
	/// the answer.
	void applyVisibility( bool raise );
	void applyPreset( int presetIndex );

	/// What a preset sets `id` to, or -1 when the preset does not cover it.
	float presetValue( int presetIndex, unsigned int id ) const;

	/// True when the host is handing back a value it already holds -- the
	/// active preset's own value echoed back, or the value it sent before the
	/// preset, still being pushed because it ignores value events. Neither is
	/// the operator moving a slider (vertigo issue #2).
	bool hostIsRestatingItself( unsigned int index, float value );
	void seedHostSaid();
	void updateAudio();
	BeamGeometry::RenderParams renderParams( const Resolved& resolved, double frameSeconds ) const;

	/// A source takes no input; an effect takes exactly one. Getting this wrong
	/// is not a compile error -- the host simply files the plugin under the wrong
	/// tab and hands it a texture it was not expecting.
	const bool overInput;

	float params[ PT_COUNT ] = {};

	/// The last value the HOST sent for each control, which is not always what
	/// params[] holds: applyPreset writes params[] and the host has not said
	/// anything. Seeded from params[] on the first parameter call.
	float hostSaid[ PT_COUNT ] = {};
	bool hostSaidSeeded = false;

	Clock clock;
	Engine engine;
	Modulation modulation;
	BeamGeometry beam;

	/// Guards the file path, which the host sets from its own thread.
	mutable std::mutex textMutex;
	std::string filePath;
	char textReturn[ 4096 ] = {};

	/// Likewise for a parameter's display value: the host is handed a bare
	/// pointer and reads it after we return.
	std::string displayValue;

	/// The host is handed a bare pointer for the About block, so the string has
	/// to outlive the call that built it.
	std::string aboutText;

	bool glReady      = false;
	bool contentDirty = false;
	long frameCounter = 0;
	double lastHostTime = -1.0;
};

} // namespace vectrix
